#!/usr/bin/env python3
"""
pymavlink_data.py - Module pour récupérer les données GPS et IMU via pymavlink
Alternative à mavlink2rest
"""

import time
import math
import threading
from pymavlink import mavutil
from typing import Optional, Dict, Any

class PymavlinkDataCollector:
    """Collecteur de données MAVLink via pymavlink avec collecte continue à 5Hz"""
    
    def __init__(self, connection_string="udpin:0.0.0.0:9002", source_system=1, source_component=1, 
                 collection_rate_hz=5.0):
        self.connection_string = connection_string
        self.source_system = source_system
        self.source_component = source_component
        self.collection_rate_hz = collection_rate_hz
        self.collection_interval = 1.0 / collection_rate_hz  # 0.2 secondes pour 5Hz
        
        # Connexion MAVLink
        self.mav = None
        self.connected = False
        
        # Cache des dernières données avec thread safety
        self._data_lock = threading.Lock()
        self.last_gps_data = {
            'lat': 0.0, 'lon': 0.0, 'alt': 0.0,
            'heading': 0.0, 'speed': 0.0, 'course': 0.0,
            'timestamp': 0.0
        }
        self.last_attitude_data = {
            'roll': 0.0, 'pitch': 0.0, 'yaw': 0.0,
            'timestamp': 0.0
        }
        
        # Thread de collecte continue
        self._collection_thread = None
        self._collection_running = False
        self._stop_event = threading.Event()
        
        # Tentative de connexion
        self.connect()
        
        # Démarrer la collecte continue si la connexion est établie
        if self.connected:
            self.start_continuous_collection()
    
    def connect(self) -> bool:
        """Établit la connexion MAVLink"""
        try:
            print(f"Connexion à {self.connection_string}...")
            self.mav = mavutil.mavlink_connection(
                self.connection_string,
                source_system=self.source_system,
                source_component=self.source_component
            )
            
            # Attendre un heartbeat pour confirmer la connexion
            if self.mav.recv_match(type='HEARTBEAT', blocking=True, timeout=5):
                self.connected = True
                print(f"✓ Connexion MAVLink établie")
                print(f"  Système cible: {self.mav.target_system}")
                print(f"  Composant cible: {self.mav.target_component}")
                return True
            else:
                print("⚠ Pas de heartbeat reçu")
                self.connected = False
                return False
                
        except Exception as e:
            print(f"✗ Erreur de connexion MAVLink: {e}")
            self.connected = False
            return False
    
    def is_connected(self) -> bool:
        """Vérifie si la connexion est active"""
        if not self.mav or not self.connected:
            return False
        
        try:
            # Vérifier si on peut encore recevoir des données
            self.mav.recv_match(type='HEARTBEAT', blocking=False, timeout=0.1)
            return True
        except:
            self.connected = False
            return False
    
    def start_continuous_collection(self):
        """Démarre la collecte continue de données MAVLink à 5Hz"""
        if self._collection_running:
            return
            
        self._collection_running = True
        self._stop_event.clear()
        self._collection_thread = threading.Thread(target=self._collection_loop, daemon=True)
        self._collection_thread.start()
        print(f"✓ Collecte continue MAVLink démarrée à {self.collection_rate_hz}Hz")
    
    def stop_continuous_collection(self):
        """Arrête la collecte continue de données MAVLink"""
        if not self._collection_running:
            return
            
        self._collection_running = False
        self._stop_event.set()
        
        if self._collection_thread and self._collection_thread.is_alive():
            self._collection_thread.join(timeout=1.0)
        
        print("✓ Collecte continue MAVLink arrêtée")
    
    def _collection_loop(self):
        """Boucle principale de collecte des données MAVLink"""
        while self._collection_running and not self._stop_event.is_set():
            start_time = time.time()
            
            try:
                # Collecter les données GPS et IMU
                self._collect_gps_data()
                self._collect_attitude_data()
                
            except Exception as e:
                print(f"Erreur dans la boucle de collecte MAVLink: {e}")
            
            # Attendre pour maintenir la fréquence de 5Hz
            elapsed = time.time() - start_time
            sleep_time = self.collection_interval - elapsed
            if sleep_time > 0:
                self._stop_event.wait(sleep_time)
    
    def _collect_gps_data(self):
        """Collecte les données GPS (méthode interne pour le thread)"""
        if not self.is_connected():
            return
        
        try:
            # Essayer d'abord GLOBAL_POSITION_INT (plus complet)
            gps_msg = self.mav.recv_match(type='GLOBAL_POSITION_INT', blocking=False, timeout=0.05)
            
            if gps_msg:
                # Extraire les données
                lat = gps_msg.lat / 1e7 if hasattr(gps_msg, 'lat') else 0.0
                lon = gps_msg.lon / 1e7 if hasattr(gps_msg, 'lon') else 0.0
                alt = gps_msg.relative_alt / 1000 if hasattr(gps_msg, 'relative_alt') else 0.0
                
                # Heading depuis le champ hdg
                heading = gps_msg.hdg / 100 if hasattr(gps_msg, 'hdg') else 0.0
                
                # Vitesse depuis vx et vy
                vx = gps_msg.vx / 100 if hasattr(gps_msg, 'vx') else 0.0  # cm/s -> m/s
                vy = gps_msg.vy / 100 if hasattr(gps_msg, 'vy') else 0.0  # cm/s -> m/s
                speed = math.sqrt(vx**2 + vy**2)
                
                # Course (cap du navire)
                course = heading  # Par défaut, le cap est le heading
                
                gps_data = {
                    'lat': lat, 'lon': lon, 'alt': alt,
                    'heading': heading, 'speed': speed, 'course': course,
                    'timestamp': time.time()
                }
                
                with self._data_lock:
                    self.last_gps_data = gps_data
                return
            
            # Si pas de GLOBAL_POSITION_INT, essayer GPS_RAW_INT
            gps_msg = self.mav.recv_match(type='GPS_RAW_INT', blocking=False, timeout=0.05)
            
            if gps_msg:
                lat = gps_msg.lat / 1e7 if hasattr(gps_msg, 'lat') else 0.0
                lon = gps_msg.lon / 1e7 if hasattr(gps_msg, 'lon') else 0.0
                alt = gps_msg.alt / 1000 if hasattr(gps_msg, 'alt') else 0.0
                speed = gps_msg.vel / 100 if hasattr(gps_msg, 'vel') else 0.0  # cm/s -> m/s
                course = gps_msg.cog / 100 if hasattr(gps_msg, 'cog') else 0.0  # centi-degrés -> degrés
                
                # Pour GPS_RAW_INT, on peut déduire le heading du course
                heading = course
                
                gps_data = {
                    'lat': lat, 'lon': lon, 'alt': alt,
                    'heading': heading, 'speed': speed, 'course': course,
                    'timestamp': time.time()
                }
                
                with self._data_lock:
                    self.last_gps_data = gps_data
            
        except Exception as e:
            print(f"Erreur lors de la collecte des données GPS: {e}")
    
    def _collect_attitude_data(self):
        """Collecte les données d'attitude (méthode interne pour le thread)"""
        if not self.is_connected():
            return
        
        try:
            # Essayer d'abord AHRS2 (plus précis)
            attitude_msg = self.mav.recv_match(type='AHRS2', blocking=False, timeout=0.05)
            
            if attitude_msg:
                roll = math.degrees(attitude_msg.roll) if hasattr(attitude_msg, 'roll') else 0.0
                pitch = math.degrees(attitude_msg.pitch) if hasattr(attitude_msg, 'pitch') else 0.0
                yaw = math.degrees(attitude_msg.yaw) if hasattr(attitude_msg, 'yaw') else 0.0
                
                attitude_data = {
                    'roll': roll, 'pitch': pitch, 'yaw': yaw,
                    'timestamp': time.time()
                }
                
                with self._data_lock:
                    self.last_attitude_data = attitude_data
                return
            
            # Si pas d'AHRS2, essayer ATTITUDE
            attitude_msg = self.mav.recv_match(type='ATTITUDE', blocking=False, timeout=0.05)
            
            if attitude_msg:
                roll = math.degrees(attitude_msg.roll) if hasattr(attitude_msg, 'roll') else 0.0
                pitch = math.degrees(attitude_msg.pitch) if hasattr(attitude_msg, 'pitch') else 0.0
                yaw = math.degrees(attitude_msg.yaw) if hasattr(attitude_msg, 'yaw') else 0.0
                
                attitude_data = {
                    'roll': roll, 'pitch': pitch, 'yaw': yaw,
                    'timestamp': time.time()
                }
                
                with self._data_lock:
                    self.last_attitude_data = attitude_data
            
        except Exception as e:
            print(f"Erreur lors de la collecte des données d'attitude: {e}")
    
    def get_gps_data(self) -> Optional[Dict[str, float]]:
        """Récupère les dernières données GPS collectées"""
        with self._data_lock:
            return self.last_gps_data.copy()
    
    def get_attitude_data(self) -> Optional[Dict[str, float]]:
        """Récupère les dernières données d'attitude collectées"""
        with self._data_lock:
            return self.last_attitude_data.copy()
    
    def get_combined_data(self) -> Dict[str, Any]:
        """Récupère toutes les données GPS et IMU combinées"""
        with self._data_lock:
            gps_data = self.last_gps_data.copy()
            attitude_data = self.last_attitude_data.copy()
        
        combined_data = {
            'timestamp': time.time(),
            'gps_valid': gps_data['lat'] != 0.0 or gps_data['lon'] != 0.0,
            'gps': gps_data,
            'attitude': attitude_data,
            'collection_rate_hz': self.collection_rate_hz,
            'gps_age': time.time() - gps_data.get('timestamp', 0.0),
            'attitude_age': time.time() - attitude_data.get('timestamp', 0.0)
        }
        
        return combined_data
    
    def test_connection(self) -> bool:
        """Teste la connexion MAVLink"""
        if not self.is_connected():
            return self.connect()
        
        try:
            # Essayer de recevoir un heartbeat
            heartbeat = self.mav.recv_match(type='HEARTBEAT', blocking=True, timeout=2)
            return heartbeat is not None
        except:
            self.connected = False
            return False
    
    def close(self):
        """Ferme la connexion MAVLink et arrête la collecte continue"""
        # Arrêter la collecte continue
        self.stop_continuous_collection()
        
        # Fermer la connexion MAVLink
        if self.mav:
            try:
                self.mav.close()
            except:
                pass
            self.mav = None
            self.connected = False
    
    def __del__(self):
        """Destructeur pour fermer la connexion"""
        self.close()

def test_pymavlink_module():
    """Test du module pymavlink_data avec collecte continue à 5Hz"""
    
    print("=== Test du module pymavlink_data avec collecte continue ===")
    print()
    
    # Créer le collecteur avec collecte à 5Hz
    collector = PymavlinkDataCollector(collection_rate_hz=5.0)
    
    if not collector.is_connected():
        print("✗ Impossible d'établir la connexion MAVLink")
        return
    
    print("✓ Connexion MAVLink établie")
    print(f"✓ Collecte continue démarrée à {collector.collection_rate_hz}Hz")
    print()
    
    # Test de récupération des données avec collecte continue
    print("Test de la collecte continue des données...")
    
    for i in range(10):
        print(f"\n--- Itération {i+1} ---")
        
        # Récupérer les données combinées
        combined_data = collector.get_combined_data()
        gps_data = combined_data['gps']
        attitude_data = combined_data['attitude']
        
        print(f"GPS: Lat={gps_data['lat']:.6f}°, Lon={gps_data['lon']:.6f}°, Alt={gps_data['alt']:.1f}m")
        print(f"     Heading={gps_data['heading']:.1f}°, Speed={gps_data['speed']:.2f} m/s")
        print(f"Attitude: Roll={attitude_data['roll']:.3f}°, Pitch={attitude_data['pitch']:.3f}°, Yaw={attitude_data['yaw']:.3f}°")
        print(f"GPS valide: {combined_data['gps_valid']}")
        print(f"Âge données GPS: {combined_data['gps_age']:.3f}s, IMU: {combined_data['attitude_age']:.3f}s")
        print(f"Fréquence collecte: {combined_data['collection_rate_hz']}Hz")
        
        time.sleep(0.5)  # Attendre 0.5s entre les tests
    
    # Fermer la connexion
    collector.close()
    print("\n✓ Test terminé")

if __name__ == "__main__":
    test_pymavlink_module()


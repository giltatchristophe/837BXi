#!/usr/bin/env python3
"""
pymavlink_data.py - Module pour récupérer les données GPS et IMU via pymavlink
Alternative à mavlink2rest
"""

import collections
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
            'heading': 0.0, 'heading_valid': False,
            'speed': 0.0, 'course': 0.0,
            'timestamp': 0.0,
        }
        self.last_attitude_data = {
            'roll': 0.0, 'pitch': 0.0, 'yaw': 0.0,
            'timestamp': 0.0,
        }
        self._last_heartbeat_time = 0.0
        self._prefer_global_pos = False
        self._last_cog = 0.0
        self._nav_buffer = collections.deque(maxlen=50)
        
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
        """Vérifie si la connexion est active via le dernier heartbeat reçu."""
        if not self.mav or not self.connected:
            return False
        if self._last_heartbeat_time == 0.0:
            return self.connected
        return (time.time() - self._last_heartbeat_time) < 5.0
    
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
                self._collect_all_data()
            except Exception as e:
                print(f"Erreur dans la boucle de collecte MAVLink: {e}")

            elapsed = time.time() - start_time
            sleep_time = self.collection_interval - elapsed
            if sleep_time > 0:
                self._stop_event.wait(sleep_time)

    def _collect_all_data(self):
        """Read all available MAVLink messages in one pass and dispatch by type."""
        if not self.mav or not self.connected:
            return

        got_global_pos = self._prefer_global_pos
        got_attitude = False
        cog_updated = False

        while True:
            try:
                msg = self.mav.recv_match(type=None, blocking=False, timeout=0.05)
            except Exception:
                self.connected = False
                return
            if msg is None:
                break

            msg_type = msg.get_type()

            if msg_type == 'HEARTBEAT':
                self._last_heartbeat_time = time.time()

            elif msg_type == 'GLOBAL_POSITION_INT':
                got_global_pos = True
                self._prefer_global_pos = True
                lat = msg.lat / 1e7 if hasattr(msg, 'lat') else 0.0
                lon = msg.lon / 1e7 if hasattr(msg, 'lon') else 0.0
                alt = msg.relative_alt / 1000 if hasattr(msg, 'relative_alt') else 0.0
                vx = msg.vx / 100 if hasattr(msg, 'vx') else 0.0
                vy = msg.vy / 100 if hasattr(msg, 'vy') else 0.0
                speed = math.sqrt(vx**2 + vy**2)
                hdg_raw = msg.hdg if hasattr(msg, 'hdg') else 65535
                if hdg_raw == 65535:
                    heading = 0.0
                    heading_valid = False
                else:
                    heading = hdg_raw / 100.0
                    heading_valid = True
                gps_data = {
                    'lat': lat, 'lon': lon, 'alt': alt,
                    'heading': heading, 'heading_valid': heading_valid,
                    'speed': speed, 'course': self._last_cog,
                    'timestamp': time.time(),
                }
                with self._data_lock:
                    self.last_gps_data = gps_data

            elif msg_type == 'GPS_RAW_INT':
                cog_raw = msg.cog if hasattr(msg, 'cog') else 65535
                if cog_raw != 65535:
                    self._last_cog = cog_raw / 100.0
                    cog_updated = True
                if not got_global_pos:
                    lat = msg.lat / 1e7 if hasattr(msg, 'lat') else 0.0
                    lon = msg.lon / 1e7 if hasattr(msg, 'lon') else 0.0
                    alt = msg.alt / 1000 if hasattr(msg, 'alt') else 0.0
                    speed = msg.vel / 100 if hasattr(msg, 'vel') else 0.0
                    gps_data = {
                        'lat': lat, 'lon': lon, 'alt': alt,
                        'heading': 0.0, 'heading_valid': False,
                        'speed': speed, 'course': self._last_cog,
                        'timestamp': time.time(),
                    }
                    with self._data_lock:
                        self.last_gps_data = gps_data

            elif msg_type == 'ATTITUDE':
                got_attitude = True
                roll = math.degrees(msg.roll) if hasattr(msg, 'roll') else 0.0
                pitch = math.degrees(msg.pitch) if hasattr(msg, 'pitch') else 0.0
                yaw = math.degrees(msg.yaw) if hasattr(msg, 'yaw') else 0.0
                attitude_data = {
                    'roll': roll, 'pitch': pitch, 'yaw': yaw,
                    'timestamp': time.time(),
                }
                with self._data_lock:
                    self.last_attitude_data = attitude_data

            elif msg_type == 'AHRS2' and not got_attitude:
                roll = math.degrees(msg.roll) if hasattr(msg, 'roll') else 0.0
                pitch = math.degrees(msg.pitch) if hasattr(msg, 'pitch') else 0.0
                yaw = math.degrees(msg.yaw) if hasattr(msg, 'yaw') else 0.0
                attitude_data = {
                    'roll': roll, 'pitch': pitch, 'yaw': yaw,
                    'timestamp': time.time(),
                }
                with self._data_lock:
                    self.last_attitude_data = attitude_data

        if cog_updated and self._prefer_global_pos:
            with self._data_lock:
                self.last_gps_data['course'] = self._last_cog

        with self._data_lock:
            if self.last_gps_data or self.last_attitude_data:
                self._nav_buffer.append({
                    'gps': dict(self.last_gps_data) if self.last_gps_data else {},
                    'attitude': dict(self.last_attitude_data) if self.last_attitude_data else {},
                    'mono': time.monotonic(),
                    'wall': time.time(),
                })

    def get_nav_for_ping(self, ping_mono: float) -> Dict[str, Any]:
        """Return the nav snapshot nearest to ping_mono (monotonic clock)."""
        with self._data_lock:
            if self._nav_buffer:
                best = min(self._nav_buffer, key=lambda e: abs(e['mono'] - ping_mono))
            else:
                now = time.time()
                best = {
                    'gps': dict(self.last_gps_data) if self.last_gps_data else {},
                    'attitude': dict(self.last_attitude_data) if self.last_attitude_data else {},
                    'mono': time.monotonic(),
                    'wall': now,
                }
            now = time.time()
            gps_ts = best['gps'].get('timestamp', 0.0)
            att_ts = best['attitude'].get('timestamp', 0.0)
            return {
                'gps': dict(best['gps']),
                'attitude': dict(best['attitude']),
                'gps_age': now - gps_ts if gps_ts else float('inf'),
                'attitude_age': now - att_ts if att_ts else float('inf'),
            }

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
        """Teste la connexion MAVLink sans consommer de messages."""
        if self.is_connected():
            return True
        return self.connect()
    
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


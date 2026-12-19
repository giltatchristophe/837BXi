#!/usr/bin/env python3
"""
DeltaT_Xi_StoreData_pymavlink.py - Version Python avec intégration pymavlink
Imagenex Technology Corp. - par Christophe Giltat

Command Prompt test program for communicating with the Model 837AXi/837BXi
multibeam sonar head via TCP/IP functions.

v1.02 - Remplacement de mavlink2rest par pymavlink pour l'intégration GPS/IMU
v1.01 - Ajout de l'intégration GPS et IMU via mavlink2rest
v1.00 - initial Python release
         - uses Data Format 11 --> 16 Bits, 500 data points
           --> please note that this code does not support other formats
"""

import socket
import struct
import time
import datetime
import os
import sys
import argparse
import configparser
from pathlib import Path
import math

# Importer le module pymavlink_data
try:
    from pymavlink_data import PymavlinkDataCollector
    MAVLINK_AVAILABLE = True
    print("GPS/IMU integration enabled via pymavlink.")
except ImportError:
    MAVLINK_AVAILABLE = False
    print("Warning: pymavlink not available. GPS/IMU integration disabled.")

VERSIONINFO = "Xi_StoreData v1.02 Python (pymavlink GPS/IMU Integration)"

class DeltaTXiStoreData:
    def __init__(self, ip_addr="192.168.0.2", port=4040, range_m=100, gain_db=5, 
                 mavlink_connection="udpin:0.0.0.0:9002", enable_mavlink=True, 
                 mavlink_collection_rate_hz=5.0):
        self.ip_addr = ip_addr
        self.port = port
        self.range = range_m
        self.gain = gain_db
        self.pulse_length = self.calc_auto_pulse_length(range_m)
        self.filter = self.get_filter_for_range(range_m)
        
        # Marquer les valeurs par défaut pour ne pas les écraser avec le fichier INI
        self.default_ip_addr = "192.168.0.2"
        self.default_range = 100
        self.default_gain = 5
        self.cli_overrides = {
            'ip_addr': ip_addr != self.default_ip_addr,
            'range': range_m != self.default_range,
            'gain': gain_db != self.default_gain
        }
        
        # Configuration pymavlink
        self.mavlink_connection = mavlink_connection
        self.enable_mavlink = enable_mavlink
        self.mavlink_collection_rate_hz = mavlink_collection_rate_hz
        self.pymavlink_collector = None
        
        # Test de la connexion pymavlink au démarrage
        if self.enable_mavlink and MAVLINK_AVAILABLE:
            try:
                self.pymavlink_collector = PymavlinkDataCollector(
                    mavlink_connection, 
                    collection_rate_hz=mavlink_collection_rate_hz
                )
                if self.pymavlink_collector.is_connected():
                    print(f"pymavlink integration enabled: {mavlink_connection} (collecte à {mavlink_collection_rate_hz}Hz)")
                else:
                    print(f"Warning: Failed to connect to MAVLink at {mavlink_connection}. Disabling GPS/IMU integration.")
                    self.enable_mavlink = False
            except Exception as e:
                print(f"Warning: Failed to initialize pymavlink: {e}. Disabling GPS/IMU integration.")
                self.enable_mavlink = False
        elif self.enable_mavlink and not MAVLINK_AVAILABLE:
            print("Warning: pymavlink not available. Disabling GPS/IMU integration.")
            self.enable_mavlink = False
        
        # Variables de communication
        self.sock = None
        self.nToRead_tcp = 8676
        self.send_packet_number = 0
        self.recv_packet_number = 0
        self.max_packet_number = 3
        self.ping_number = 0
        
        # Variables de données
        self.raw_sonar_packets = bytearray(100000)
        self.raw_sonar_packets_ctr = 0
        self.total_raw_sonar_packets = 0
        
        # Variables de fichier
        self.record_file = None
        self.record_file_open = False
        self.record_filename = ""
        self.nRecBytes = 0
        self.rep_rate = 0
        self.last_nBytes = 0  # Pour stocker la taille du ping précédent
        self.current_file_size = 0  # Taille actuelle du fichier IGX
        self.max_file_size = 1 * 1024 * 1024 * 1024  # 1 Go en bytes
        self.file_sequence_number = 1  # Numéro de séquence pour les fichiers multiples
        
        # Variables de timing
        self.clock_sec = 0
        self.old_clock_sec = 0
        self.period = 0
        self.avg_period = 0
        self.cp_ctr = 0
        
        # Variables GPS/IMU
        self.current_gps_data = {
            'lat': 0.0, 'lon': 0.0, 'alt': 0.0,
            'heading': 0.0, 'heading_valid': False,
            'roll': 0.0, 'pitch': 0.0,
            'speed': 0.0, 'course': 0.0, 'yaw': 0.0,
        }
        
        # Buffers
        self.ser_sw = bytearray(128)
        self.ser_sw_ping = bytearray(1024)
        self.ser_sw_tcp = bytearray(2000)
        self.ser_buf_tcp = bytearray(9000)

    def calc_auto_pulse_length(self, range_m):
        """Calcule la longueur d'impulsion automatique basée sur la portée"""
        pulse_length_map = {
            1: 30,    # 1.5m
            3: 30,    # 3m
            5: 30,    # 5m
            10: 30,   # 10m
            20: 60,   # 20m
            30: 200,  # 30m
            40: 300,  # 40m
            50: 300,  # 50m
            60: 300,  # 60m
            80: 600,  # 80m
            100: 600, # 100m
            150: 1200, # 150m
            200: 1200, # 200m
            250: 1200  # 250m
        }
        return pulse_length_map.get(range_m, 600)

    def get_filter_for_range(self, range_m):
        """Retourne le filtre approprié pour la portée donnée"""
        filter_map = {
            1: 0,     # 30kHz
            3: 0,     # 30kHz
            5: 0,     # 30kHz
            10: 0,    # 30kHz
            20: 1,    # 15kHz
            30: 9,    # 5.0kHz
            40: 8,    # 3.0kHz
            50: 8,    # 3.0kHz
            60: 8,    # 3.0kHz
            80: 3,    # 2kHz
            100: 3,   # 2kHz
            150: 11,  # 1kHz
            200: 11,  # 1kHz
            250: 11   # 1kHz
        }
        return filter_map.get(range_m, 3)

    def get_date_time(self):
        """Obtient la date et l'heure actuelles - format exact comme dans le code C"""
        now = datetime.datetime.now()
        self._now = now
        self.disk_date = now.strftime("%d-%b-%Y")
        self.disk_time = now.strftime("%H:%M:%S")
        self.date_time = f"{self.disk_date}  {self.disk_time}"
        self.clock_milliseconds_buf = f".{now.microsecond//1000:03d}"
        self.clock_sec = now.second

    def make_auto_igx_file(self, new_session=True):
        """Crée un nom de fichier IGX automatique basé sur la date et l'heure"""
        if new_session:
            # Nouveau fichier pour une nouvelle session
            self.get_date_time()
            
            # Format: YYYYMMDD-HHMMSS-XXXX.IGX
            self.base_timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            
            # Chercher le prochain numéro de séquence
            existing_files = list(Path(".").glob(f"{self.base_timestamp}-*.IGX"))
            
            if existing_files:
                max_num = 0
                for file in existing_files:
                    try:
                        num_str = file.stem.split("-")[-1]
                        num = int(num_str)
                        max_num = max(max_num, num)
                    except (ValueError, IndexError):
                        continue
                self.file_sequence_number = max_num + 1
            else:
                self.file_sequence_number = 1
        else:
            # Fichier suivant dans la même session (rotation automatique)
            self.file_sequence_number += 1
            
        if self.file_sequence_number > 9999:
            self.file_sequence_number = 9999
            
        self.record_filename = f"{self.base_timestamp}-{self.file_sequence_number:04d}.IGX"
        return self.record_filename

    def open_record_file(self, new_session=True):
        """Ouvre le fichier d'enregistrement"""
        self.make_auto_igx_file(new_session)
        try:
            self.record_file = open(self.record_filename, 'wb')
            self.record_file_open = True
            self.current_file_size = 0  # Réinitialiser la taille du fichier
            print(f"Fichier d'enregistrement ouvert: {self.record_filename}")
        except Exception as e:
            print(f"Erreur lors de l'ouverture du fichier: {e}")
            self.record_file_open = False

    def close_record_file(self):
        """Ferme le fichier d'enregistrement"""
        if self.record_file_open and self.record_file:
            self.record_file.close()
            self.record_file_open = False
            print(f"Fichier fermé: {self.record_filename}")

    def rotate_file_if_needed(self):
        """Vérifie si le fichier doit être tourné et le fait si nécessaire"""
        if self.current_file_size >= self.max_file_size:
            # Fermer le fichier actuel
            old_filename = self.record_filename
            old_size_mb = self.current_file_size / (1024 * 1024)
            self.close_record_file()
            
            # Message de log pour la rotation
            rotation_msg = f"Rotation du fichier: {old_filename} ({old_size_mb:.1f} MB) → "
            
            # Ouvrir un nouveau fichier avec le même timestamp de base
            self.open_record_file(new_session=False)
            
            rotation_msg += f"{self.record_filename}"
            
            # Log selon le contexte (GUI ou CLI)
            if hasattr(self, 'gui_instance') and self.gui_instance:
                self.gui_instance.log_message(rotation_msg)
            else:
                print(rotation_msg)
            
            return True
        return False

    def set_switches_imxd(self):
        """Configure les commutateurs IMXD"""
        # Initialiser les buffers
        self.ser_sw = bytearray(128)
        self.ser_sw_ping = bytearray(1024)
        
        # Header IMXD
        self.ser_sw[0:4] = b'IMXD'
        
        # Command Type Header = 1
        struct.pack_into('<H', self.ser_sw, 4, 1)
        
        # Command Type Version = 0
        struct.pack_into('<H', self.ser_sw, 6, 0)
        
        # Transaction Number
        struct.pack_into('<H', self.ser_sw, 8, self.send_packet_number)
        
        # Head ID et Reserved
        self.ser_sw[10] = 0
        self.ser_sw[11] = 0
        
        # Max Transaction Bytes
        struct.pack_into('<I', self.ser_sw, 12, self.nToRead_tcp)
        
        # Data Format = 11
        struct.pack_into('<H', self.ser_sw, 16, 11)
        
        # Configuration du ping
        # Sonar Command et Sensor Command
        struct.pack_into('<I', self.ser_sw_ping, 0, 0)
        struct.pack_into('<I', self.ser_sw_ping, 4, 0)
        
        # Operating Range in meters
        struct.pack_into('<f', self.ser_sw_ping, 8, float(self.range))
        
        # Range Offset in meters
        struct.pack_into('<f', self.ser_sw_ping, 12, 0.0)
        
        # Frequency in Hz
        struct.pack_into('<f', self.ser_sw_ping, 16, 260000.0)
        
        # Absorption - one way in dB/m
        struct.pack_into('<f', self.ser_sw_ping, 20, 0.06)
        
        # Pulse Length in seconds
        struct.pack_into('<f', self.ser_sw_ping, 24, self.pulse_length * 0.000001)
        
        # Transmit Delay in seconds
        struct.pack_into('<f', self.ser_sw_ping, 28, 0.0)
        
        # Data Points
        struct.pack_into('<H', self.ser_sw_ping, 32, 500)
        
        # Data Bits
        self.ser_sw_ping[34] = 16
        
        # Reserved
        self.ser_sw_ping[35] = 0
        
        # Filter
        struct.pack_into('<I', self.ser_sw_ping, 36, self.filter + 1)
        
        # Requested Base Sample Resolution
        struct.pack_into('<f', self.ser_sw_ping, 40, 0.01)
        
        # Gain in dB
        struct.pack_into('<H', self.ser_sw_ping, 44, self.gain)
        
        # Reserved
        struct.pack_into('<H', self.ser_sw_ping, 46, 0)
        
        # External Trigger Delay
        struct.pack_into('<f', self.ser_sw_ping, 48, 0.0)

    def send_tcp_sonar_switches_imxd(self):
        """Envoie les commutateurs sonar via TCP"""
        self.set_switches_imxd()
        
        # Préparer le buffer TCP
        if self.send_packet_number == 0:
            # Réinitialiser le compteur au début du nouveau ping (comme dans le code C)
            self.raw_sonar_packets_ctr = 0
            
            self.ser_sw_tcp[0:128] = self.ser_sw[0:128]
            self.ser_sw_tcp[128:128+1024] = self.ser_sw_ping[0:1024]
            nBytes = 128 + 1024
            
            # Copier les données IMXD complètes dans RawSonarPackets (comme dans le code C)
            # Pour send_packet_number == 0, copier toujours 128 + 1024 bytes
            for i in range(128):
                self.raw_sonar_packets[self.raw_sonar_packets_ctr] = self.ser_sw[i]
                self.raw_sonar_packets_ctr += 1
            for i in range(1024):
                self.raw_sonar_packets[self.raw_sonar_packets_ctr] = self.ser_sw_ping[i]
                self.raw_sonar_packets_ctr += 1
        else:
            self.ser_sw_tcp[0:128] = self.ser_sw[0:128]
            nBytes = 128
            
            # Copier seulement l'en-tête IMXD (comme dans le code C)
            for i in range(128):
                self.raw_sonar_packets[self.raw_sonar_packets_ctr] = self.ser_sw[i]
                self.raw_sonar_packets_ctr += 1
        
        try:
            # Envoyer les données
            self.sock.send(self.ser_sw_tcp[:nBytes])
            return True
        except Exception as e:
            print(f"Erreur d'envoi TCP: {e}")
            return False

    def recv_tcp_sonar_data_imxu(self):
        """Reçoit les données sonar via TCP"""
        try:
            # Vérifier si le socket est valide avant de l'utiliser
            if not self.sock:
                return False

            nLeft = self.nToRead_tcp
            index = 0
            
            while nLeft > 0:
                data = self.sock.recv(nLeft)
                if not data:  # Connection closed
                    print("Connexion fermée par le serveur")
                    return False
                
                data_len = len(data)
                self.ser_buf_tcp[index:index+data_len] = data
                index += data_len
                nLeft -= data_len
            
            return True
        except socket.error as e:
            # Une erreur "Bad file descriptor" (errno 9) peut se produire si le socket est fermé
            # pendant que le thread de réception attend des données.
            if e.errno == 9:
                print("Le socket a été fermé, arrêt de la réception.")
            else:
                print(f"Erreur de socket TCP: {e}")
            return False
        except Exception as e:
            print(f"Erreur de réception TCP: {e}")
            return False

    def update_gps_imu_data(self):
        """Met à jour les données GPS et IMU depuis pymavlink (collecte continue à 5Hz)"""
        if not self.enable_mavlink or not self.pymavlink_collector:
            return

        try:
            # Récupérer les données combinées depuis le cache thread-safe
            combined_data = self.pymavlink_collector.get_combined_data()
            
            if combined_data:
                gps_data = combined_data['gps']
                attitude_data = combined_data['attitude']
                
                if gps_data:
                    self.current_gps_data.update(gps_data)
                    self.current_gps_data['gps_timestamp'] = gps_data.get('timestamp', 0.0)

                if attitude_data:
                    self.current_gps_data['pitch'] = attitude_data.get('pitch', 0.0)
                    self.current_gps_data['roll'] = attitude_data.get('roll', 0.0)
                    self.current_gps_data['yaw'] = attitude_data.get('yaw', 0.0)
                    self.current_gps_data['attitude_timestamp'] = attitude_data.get('timestamp', 0.0)
                
                # Ajouter des informations sur la fraîcheur des données pour le debug
                self.current_gps_data['gps_age'] = combined_data.get('gps_age', 0.0)
                self.current_gps_data['attitude_age'] = combined_data.get('attitude_age', 0.0)

        except Exception as e:
            print(f"Erreur lors de la mise à jour des données GPS/IMU: {e}")

    def create_external_sensor_data(self):
        """Crée les données de capteurs externes avec le heading MAVLink"""
        # Structure des capteurs externes selon le format IGX
        # Format: Header + Timestamp + Data
        
        external_data = bytearray()
        
        if self.enable_mavlink and self.current_gps_data['heading'] != 0.0:
            # Header du capteur externe (16 bytes)
            sensor_header = bytearray(16)
            
            # Sensor ID (4 bytes) - Utilisons un ID unique pour MAVLink heading
            struct.pack_into('<I', sensor_header, 0, 0x4D41564C)  # "MAVL" en ASCII
            
            # Data Length (4 bytes) - Taille des données qui suivent
            data_length = 20  # Timestamp (8) + Heading (4) + Status (4) + Reserved (4)
            struct.pack_into('<I', sensor_header, 4, data_length)
            
            # Sensor Type (2 bytes) - 1 = Compass/Heading
            struct.pack_into('<H', sensor_header, 8, 1)
            
            # Sensor Status (2 bytes) - 1 = Valid
            sensor_status = 1 if self.current_gps_data['heading'] != 0.0 else 0
            struct.pack_into('<H', sensor_header, 10, sensor_status)
            
            # Reserved (4 bytes)
            struct.pack_into('<I', sensor_header, 12, 0)
            
            # Données du capteur (20 bytes)
            sensor_data = bytearray(20)
            
            # Timestamp (8 bytes) - Utiliser le timestamp du ping
            current_time = datetime.datetime.now()
            timestamp_ms = int(current_time.timestamp() * 1000)
            struct.pack_into('<Q', sensor_data, 0, timestamp_ms)
            
            # Heading en degrés (4 bytes float)
            struct.pack_into('<f', sensor_data, 8, self.current_gps_data['heading'])
            
            # Quality indicator (4 bytes) - Âge des données GPS
            gps_age = self.current_gps_data.get('gps_age', 0.0)
            quality = max(0, min(100, int(100 - gps_age * 10)))  # Qualité basée sur l'âge
            struct.pack_into('<I', sensor_data, 12, quality)
            
            # Reserved (4 bytes)
            struct.pack_into('<I', sensor_data, 16, 0)
            
            # Assembler les données complètes
            external_data.extend(sensor_header)
            external_data.extend(sensor_data)
        
        return external_data

    def calc_period(self):
        """Calcule la période entre les pings"""
        now = datetime.datetime.now()
        current_time = now.timestamp()
        current_milli = now.microsecond // 1000
        
        if hasattr(self, 'old_tbuf_time'):
            period = (current_time - self.old_tbuf_time) * 1000
            period += current_milli - self.old_tbuf_milli
            
            self.avg_period += period
            self.cp_ctr += 1
            
            if self.cp_ctr >= 10:
                self.cp_ctr = 0
                self.avg_period = self.avg_period // 10
                if self.avg_period > 10000:
                    self.avg_period = 0
                self.rep_rate = int(self.avg_period)
                if self.rep_rate > 2000:
                    self.rep_rate = 2000
                self.avg_period = 0
        
        self.old_tbuf_time = current_time
        self.old_tbuf_milli = current_milli

    def write_ping_to_file(self):
        """Écrit les données de ping dans le fichier IGX avec intégration GPS/IMU"""
        if not self.record_file_open:
            return
        
        # Vérifier si une rotation de fichier est nécessaire avant l'écriture
        self.rotate_file_if_needed()
        
        # Mettre à jour les données GPS/IMU avant l'écriture
        self.update_gps_imu_data()
            
        # Calculer les tailles
        num_ping_file_header_bytes = 2048
        num_device_offset_bytes = 1024
        num_internal_sensor_bytes = 0
        
        # Préparer les données de capteurs externes (heading MAVLink)
        external_sensor_data = self.create_external_sensor_data()
        num_external_sensor_bytes = len(external_sensor_data)
        
        num_sonar_bytes = self.total_raw_sonar_packets
        
        nBytes = (num_ping_file_header_bytes + num_device_offset_bytes + 
                 num_sonar_bytes + num_internal_sensor_bytes + num_external_sensor_bytes)
        
        # Créer le buffer
        pbBuf = bytearray(nBytes)
        
        # Header IGX
        pbBuf[0:3] = b'IGX'
        pbBuf[3] = 2  # Sonar Type: 837AXi/837BXi
        
        # Total Bytes this ping
        struct.pack_into('<I', pbBuf, 4, nBytes)
        
        # IGX File Version = 1.01
        struct.pack_into('<H', pbBuf, 8, 1)
        
        # Ping Timestamp - Format exact comme dans le code C
        self.get_date_time()
        month_num = self._now.month
        month_str_formatted = f"{month_num:02d}"
        
        # Format exact comme dans le code C: DDMMYYYYHHMMSSmmm0
        # Le code C utilise directement les caractères ASCII, pas ord()
        pbBuf[10] = ord(self.disk_date[0])  # D
        pbBuf[11] = ord(self.disk_date[1])  # D
        pbBuf[12] = ord(month_str_formatted[0])  # M
        pbBuf[13] = ord(month_str_formatted[1])  # M
        pbBuf[14] = ord(self.disk_date[7])  # Y
        pbBuf[15] = ord(self.disk_date[8])  # Y
        pbBuf[16] = ord(self.disk_date[9])  # Y
        pbBuf[17] = ord(self.disk_date[10])  # Y
        pbBuf[18] = ord(self.disk_time[0])  # H
        pbBuf[19] = ord(self.disk_time[1])  # H
        pbBuf[20] = ord(self.disk_time[3])  # M
        pbBuf[21] = ord(self.disk_time[4])  # M
        pbBuf[22] = ord(self.disk_time[6])  # S
        pbBuf[23] = ord(self.disk_time[7])  # S
        pbBuf[24] = ord(self.clock_milliseconds_buf[1])  # msec
        pbBuf[25] = ord(self.clock_milliseconds_buf[2])  # msec
        pbBuf[26] = ord(self.clock_milliseconds_buf[3])  # msec
        pbBuf[27] = ord('0')
        
        pbBuf[28] = 0  # Reserved
        
        # Program Version - Format exact comme dans le code C
        version_str = VERSIONINFO
        # Copier exactement comme dans le code C: for(i=0;i<30;i++) pbBuf[29+i] = buf[i];
        for i in range(30):
            if i < len(version_str):
                pbBuf[29 + i] = ord(version_str[i])
            else:
                pbBuf[29 + i] = 0  # Null padding
        
        # Byte Offset to previous ping "IGX" header
        struct.pack_into('<I', pbBuf, 59, self.last_nBytes)
        
        # Status bytes
        pbBuf[63] = 0x00  # Status Byte 1
        pbBuf[64] = 0     # Status Byte 2
        sb3 = 0x00
        gps_age = self.current_gps_data.get('gps_age', float('inf'))
        attitude_age = self.current_gps_data.get('attitude_age', float('inf'))
        heading_valid = self.current_gps_data.get('heading_valid', False)
        gps_valid = (
            (self.current_gps_data['lat'] != 0.0 or self.current_gps_data['lon'] != 0.0)
            and gps_age < 5.0
        )
        attitude_fresh = (
            self.current_gps_data.get('attitude_timestamp', 0.0) > 0.0
            and attitude_age < 2.0
        )
        if gps_valid:
            sb3 |= 0x01
        if attitude_fresh:
            sb3 |= 0x02
        if attitude_fresh and heading_valid:
            sb3 |= 0x08
        pbBuf[65] = sb3
        pbBuf[66:70] = b'\x00\x00\x00\x00'  # Status Bytes 4-7
        
        # Video Frame Length
        struct.pack_into('<I', pbBuf, 71, 0)
        
        # Ping File Header Length
        struct.pack_into('<I', pbBuf, 75, num_ping_file_header_bytes)
        
        # Byte offset to Device Offsets
        struct.pack_into('<I', pbBuf, 79, num_ping_file_header_bytes)
        
        # Device Offsets Length
        struct.pack_into('<I', pbBuf, 83, num_device_offset_bytes)
        
        # Byte offset to Sonar Packets
        struct.pack_into('<I', pbBuf, 87, num_ping_file_header_bytes + num_device_offset_bytes)
        
        # Sonar Packets Length
        struct.pack_into('<I', pbBuf, 91, num_sonar_bytes)
        
        # Byte offset to Internal Sensors
        struct.pack_into('<I', pbBuf, 95, num_ping_file_header_bytes + num_device_offset_bytes + num_sonar_bytes)
        
        # Internal Sensors Length
        struct.pack_into('<I', pbBuf, 99, num_internal_sensor_bytes)
        
        # Byte offset to External Sensors
        struct.pack_into('<I', pbBuf, 103, num_ping_file_header_bytes + num_device_offset_bytes + num_sonar_bytes + num_internal_sensor_bytes)
        
        # External Sensors Length
        struct.pack_into('<I', pbBuf, 107, num_external_sensor_bytes)
        
        # Configuration parameters
        pbBuf[319] = 0  # transducer down/up, normal/overlapped
        pbBuf[320] = self.gain
        
        # Profile Tilt Angle
        struct.pack_into('<f', pbBuf, 321, 0.0)
        
        # Range Offset
        struct.pack_into('<f', pbBuf, 325, 0.0)
        
        # Absorption
        struct.pack_into('<f', pbBuf, 329, 0.06)
        
        # Averaged pings
        pbBuf[333] = 0
        
        # Pulse length
        struct.pack_into('<I', pbBuf, 334, self.pulse_length)
        
        # Sound Velocity
        struct.pack_into('<f', pbBuf, 338, 1500.0)
        
        # Acoustic Transmit Frequency
        struct.pack_into('<f', pbBuf, 342, 260000.0)
        
        # Sonar Ping Repetition Rate
        struct.pack_into('<f', pbBuf, 346, 0.001 * self.rep_rate)
        
        # Display Gain
        pbBuf[350] = 50
        
        # Number of beams
        struct.pack_into('<H', pbBuf, 351, 240)
        
        # Samples per beam
        struct.pack_into('<I', pbBuf, 353, 500)
        
        # Sector size
        struct.pack_into('<f', pbBuf, 357, 120.0)
        
        # Start angle
        struct.pack_into('<f', pbBuf, 361, 0.0)
        
        # Angle increment
        struct.pack_into('<f', pbBuf, 365, 0.5)
        
        # Acoustic operating range
        struct.pack_into('<f', pbBuf, 369, float(self.range))
        
        # Range resolution
        struct.pack_into('<f', pbBuf, 373, float(self.range) / 500)
        
        # Ping number
        struct.pack_into('<I', pbBuf, 377, self.ping_number)
        
        # Altitude (depuis GPS/IMU)
        struct.pack_into('<f', pbBuf, 381, self.current_gps_data['alt'])
        
        # Intensity Data Width
        pbBuf[385] = 8
        
        # Average water column sound velocity
        struct.pack_into('<f', pbBuf, 386, 1500.0)
        
        # Sonar Depth
        struct.pack_into('<f', pbBuf, 390, 0.0)
        
        # Latitude (depuis GPS)
        struct.pack_into('<d', pbBuf, 394, self.current_gps_data['lat'])
        
        # Longitude (depuis GPS)
        struct.pack_into('<d', pbBuf, 402, self.current_gps_data['lon'])
        
        # Ships Speed (m/s → knots per IGX spec)
        struct.pack_into('<f', pbBuf, 410, self.current_gps_data['speed'] * 1.94384)
        
        # Ships Course (depuis GPS/IMU)
        struct.pack_into('<f', pbBuf, 414, self.current_gps_data['course'])
        
        # Heading (depuis GPS/IMU)
        struct.pack_into('<f', pbBuf, 418, self.current_gps_data['heading'])
        
        # Pitch (depuis IMU)
        struct.pack_into('<f', pbBuf, 422, self.current_gps_data['pitch'])
        
        # Roll (depuis IMU)
        struct.pack_into('<f', pbBuf, 426, self.current_gps_data['roll'])
        
        # Heave
        struct.pack_into('<f', pbBuf, 430, 0.0)
        
        # X-Offset
        struct.pack_into('<f', pbBuf, 434, 0.0)
        
        # Y-Offset
        struct.pack_into('<f', pbBuf, 438, 0.0)
        
        # Z-Offset
        struct.pack_into('<f', pbBuf, 442, 0.0)

        # Legacy PRH (bytes 446-454)
        if sb3 & 0x02:
            pbBuf[446] = 4  # TSS1
            for field_val, offset in [(self.current_gps_data['pitch'], 447),
                                      (self.current_gps_data['roll'], 449),
                                      (self.current_gps_data['heading'], 451)]:
                if field_val < 0.0:
                    raw = int(field_val * 65536 / 360.0 + 65536)
                else:
                    raw = int(field_val * 65536 / 360.0)
                struct.pack_into('<H', pbBuf, offset, raw & 0xFFFF)
            pbBuf[453] = 0
            pbBuf[454] = 0

        # Raw Sonar Data - Copier exactement comme dans le code C
        pbctr = num_ping_file_header_bytes + num_device_offset_bytes
        # Copier exactement comme dans le code C: for(i=0;i<num_sonar_bytes;i++) pbBuf[pbctr++] = RawSonarPackets[i];
        for i in range(num_sonar_bytes):
            if i < len(self.raw_sonar_packets):
                pbBuf[pbctr + i] = self.raw_sonar_packets[i]
        
        # External Sensor Data - Ajouter les données de capteurs externes
        if num_external_sensor_bytes > 0:
            external_data_offset = num_ping_file_header_bytes + num_device_offset_bytes + num_sonar_bytes + num_internal_sensor_bytes
            for i in range(num_external_sensor_bytes):
                if i < len(external_sensor_data):
                    pbBuf[external_data_offset + i] = external_sensor_data[i]
        
        # Écrire dans le fichier
        try:
            self.record_file.write(pbBuf)
            self.record_file.flush()
            self.nRecBytes += len(pbBuf)
            self.current_file_size += len(pbBuf)  # Tracker la taille du fichier actuel
            
            # Log avec informations GPS/IMU et taille du fichier
            log_msg = f"\nÉcriture dans le fichier: {self.record_filename} - {self.nRecBytes//1024} kbytes (fichier: {self.current_file_size/(1024*1024):.1f} MB)"
            if self.enable_mavlink:
                gps_age = self.current_gps_data.get('gps_age', 0.0)
                attitude_age = self.current_gps_data.get('attitude_age', 0.0)
                log_msg += f" (GPS: {self.current_gps_data['lat']:.6f}, {self.current_gps_data['lon']:.6f}, Alt: {self.current_gps_data['alt']:.1f}m)"
                log_msg += f" [GPS âge: {gps_age:.3f}s, IMU âge: {attitude_age:.3f}s]"
                if num_external_sensor_bytes > 0:
                    log_msg += f" [Capteur externe: Heading {self.current_gps_data['heading']:.1f}°, {num_external_sensor_bytes} bytes]"
            
            if hasattr(self, 'gui_instance') and self.gui_instance:
                self.gui_instance.log_message(log_msg)
            else:
                print(log_msg)
            
            # Mettre à jour last_nBytes pour le prochain ping
            self.last_nBytes = nBytes
                
        except Exception as e:
            error_msg = f"Erreur d'écriture dans le fichier: {e}"
            if hasattr(self, 'gui_instance') and self.gui_instance:
                self.gui_instance.log_message(error_msg)
            else:
                print(error_msg)

    def read_ini_file(self):
        """Lit le fichier de configuration INI - respecte les paramètres CLI"""
        config_file = "DeltaT_Xi_StoreData.INI"
        if os.path.exists(config_file):
            config = configparser.ConfigParser()
            config.read(config_file)
            
            if 'Settings' in config:
                # Ne charger les valeurs du fichier INI que si elles n'ont pas été 
                # explicitement définies en ligne de commande
                if not self.cli_overrides.get('ip_addr', False):
                    self.ip_addr = config.get('Settings', 'IPAddress', fallback=self.ip_addr)
                
                if not self.cli_overrides.get('range', False):
                    self.range = config.getint('Settings', 'Range', fallback=self.range)
                    # Recalculer pulse_length et filter si range change
                    self.pulse_length = self.calc_auto_pulse_length(self.range)
                    self.filter = self.get_filter_for_range(self.range)
                
                if not self.cli_overrides.get('gain', False):
                    self.gain = config.getint('Settings', 'Gain', fallback=self.gain)

    def write_ini_file(self):
        """Écrit le fichier de configuration INI"""
        config = configparser.ConfigParser()
        config['Settings'] = {
            'IPAddress': self.ip_addr,
            'Range': str(self.range),
            'Gain': str(self.gain)
        }
        
        with open("DeltaT_Xi_StoreData.INI", 'w') as configfile:
            config.write(configfile)

    def run_with_gui(self, gui_instance):
        """Version de run compatible avec l'interface graphique avec intégration GPS/IMU"""
        print(f"IP Address: {self.ip_addr}")
        print(f"Port:       {self.port}")
        print(f"Range:      {self.range}m")
        print(f"Gain:       {self.gain}dB")
        if self.enable_mavlink:
            print(f"pymavlink: {self.mavlink_connection}")
        else:
            print("pymavlink: Désactivé")
        
        # Stocker la référence GUI pour les logs
        self.gui_instance = gui_instance
        
        # Lire la configuration
        self.read_ini_file()
        
        try:
            # Créer le socket
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(10.0)
            
            # Se connecter
            gui_instance.log_message(f"Connexion à {self.ip_addr}:{self.port}...")
            self.sock.connect((self.ip_addr, self.port))
            gui_instance.log_message("Connexion établie!")
            
            # Ouvrir le fichier d'enregistrement
            self.open_record_file()
            gui_instance.log_message(f"Fichier d'enregistrement ouvert: {self.record_filename}")
            
            gui_instance.log_message("Acquisition démarrée - Appuyez sur Arrêter pour terminer")
            
            # Boucle principale
            while gui_instance.is_running:
                if self.send_packet_number == 0:
                    self.get_date_time()
                    gui_instance.log_message(f"Envoi des commutateurs... {self.range}m, {self.gain}dB")
                    # Le compteur sera réinitialisé dans send_tcp_sonar_switches_imxd() si nécessaire
                
                if self.send_tcp_sonar_switches_imxd():
                    recv = False
                    if self.recv_tcp_sonar_data_imxu():
                        if self.ser_buf_tcp[0:4] == b'IMXU':
                            recv = True
                            self.recv_packet_number = (self.ser_buf_tcp[9] << 8) | self.ser_buf_tcp[8]
                            
                            # Copier les données IMXU dans raw_sonar_packets (comme dans le code C)
                            for i in range(self.nToRead_tcp):
                                self.raw_sonar_packets[self.raw_sonar_packets_ctr] = self.ser_buf_tcp[i]
                                self.raw_sonar_packets_ctr += 1
                            
                            if hasattr(self, 'gui_instance') and self.gui_instance:
                                self.gui_instance.log_message(f"Données IMXU reçues: packet {self.recv_packet_number}")
                
                if self.recv_packet_number >= self.max_packet_number:
                    self.calc_period()
                    self.total_raw_sonar_packets = self.raw_sonar_packets_ctr
                    
                    if self.record_file_open:
                        self.write_ping_to_file()
                        
                        # Log avec informations GPS/IMU et taille du fichier
                        log_msg = f"Ping #{self.ping_number} enregistré - {self.nRecBytes//1024} kbytes (fichier: {self.current_file_size/(1024*1024):.1f} MB)"
                        if self.enable_mavlink and self.current_gps_data['lat'] != 0.0:
                            gps_age = self.current_gps_data.get('gps_age', 0.0)
                            attitude_age = self.current_gps_data.get('attitude_age', 0.0)
                            log_msg += f" (GPS: {self.current_gps_data['lat']:.6f}, {self.current_gps_data['lon']:.6f}, Alt: {self.current_gps_data['alt']:.1f}m)"
                            log_msg += f" [GPS âge: {gps_age:.3f}s, IMU âge: {attitude_age:.3f}s @ {self.mavlink_collection_rate_hz}Hz]"
                        gui_instance.log_message(log_msg)
                    
                    self.send_packet_number = 0
                    self.ping_number += 1
                    # La réinitialisation de raw_sonar_packets_ctr est maintenant gérée dans send_tcp_sonar_switches_imxd()
                
                if recv:
                    if self.recv_packet_number == self.send_packet_number:
                        self.send_packet_number += 1
                    if self.send_packet_number > self.max_packet_number:
                        self.send_packet_number = 0
                
        except Exception as e:
            gui_instance.log_message(f"Erreur: {e}")
        finally:
            # Nettoyage
            if self.record_file_open:
                self.close_record_file()
                gui_instance.log_message("Fichier d'enregistrement fermé")
            
            if self.sock:
                self.sock.close()
                gui_instance.log_message("Connexion fermée")
            
            # Sauvegarder la configuration
            self.write_ini_file()
            
            gui_instance.log_message("Acquisition terminée")

    def run(self):
        """Fonction principale"""
        print(f"IP Address: {self.ip_addr}")
        print(f"Port:       {self.port}")
        print(f"Range:      {self.range}m")
        print(f"Gain:       {self.gain}dB")
        
        # Lire la configuration
        self.read_ini_file()
        
        try:
            # Créer le socket
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(10.0)
            
            # Se connecter
            print(f"Connexion à {self.ip_addr}:{self.port}...")
            self.sock.connect((self.ip_addr, self.port))
            print("Connexion établie!")
            
            # Ouvrir le fichier d'enregistrement
            self.open_record_file()
            
            print("\nAppuyez sur Ctrl+C pour arrêter...")
            
            # Boucle principale
            while True:
                if self.send_packet_number == 0:
                    self.get_date_time()
                    print(f"\n\nEnvoi des commutateurs...    {self.range}m, {self.gain}dB")
                    # Le compteur sera réinitialisé dans send_tcp_sonar_switches_imxd() si nécessaire
                
                if self.send_tcp_sonar_switches_imxd():
                    recv = False
                    if self.recv_tcp_sonar_data_imxu():
                        if self.ser_buf_tcp[0:4] == b'IMXU':
                            recv = True
                            self.recv_packet_number = (self.ser_buf_tcp[9] << 8) | self.ser_buf_tcp[8]
                            
                            # Copier les données IMXU dans raw_sonar_packets (comme dans le code C)
                            for i in range(self.nToRead_tcp):
                                self.raw_sonar_packets[self.raw_sonar_packets_ctr] = self.ser_buf_tcp[i]
                                self.raw_sonar_packets_ctr += 1
                            
                            print(f"Données IMXU reçues: packet {self.recv_packet_number}")
                
                if self.recv_packet_number >= self.max_packet_number:
                    self.calc_period()
                    self.total_raw_sonar_packets = self.raw_sonar_packets_ctr
                    
                    if self.record_file_open:
                        self.write_ping_to_file()
                    
                    self.send_packet_number = 0
                    self.ping_number += 1
                    # La réinitialisation de raw_sonar_packets_ctr est maintenant gérée dans send_tcp_sonar_switches_imxd()
                
                if recv:
                    if self.recv_packet_number == self.send_packet_number:
                        self.send_packet_number += 1
                    if self.send_packet_number > self.max_packet_number:
                        self.send_packet_number = 0
                
        except KeyboardInterrupt:
            print("\n\nArrêt demandé par l'utilisateur...")
        except Exception as e:
            print(f"\nErreur: {e}")
        finally:
            # Nettoyage
            if self.record_file_open:
                self.close_record_file()
            
            if self.sock:
                self.sock.close()
            
            # Sauvegarder la configuration
            self.write_ini_file()
            
            print("\nProgramme terminé.")

def main():
    parser = argparse.ArgumentParser(description='DeltaT Xi StoreData - Communication avec sonar multibeam 837AXi/837BXi avec intégration GPS/IMU')
    parser.add_argument('--ip', default='192.168.0.2', help='Adresse IP du sonar (défaut: 192.168.0.2)')
    parser.add_argument('--port', type=int, default=4040, help='Port TCP (défaut: 4040)')
    parser.add_argument('--range', type=int, default=100, 
                       choices=[1, 3, 5, 10, 20, 30, 40, 50, 60, 80, 100, 150, 200, 250],
                       help='Portée en mètres (défaut: 100)')
    parser.add_argument('--gain', type=int, default=10, 
                       help='Gain en dB (0-20, défaut: 10)')
    parser.add_argument('--mavlink', default='udpin:0.0.0.0:9002',
                       help='Connexion MAVLink (défaut: udpin:0.0.0.0:9002)')
    parser.add_argument('--mavlink-rate', type=float, default=5.0,
                       help='Fréquence de collecte MAVLink en Hz (défaut: 5.0)')
    parser.add_argument('--no-mavlink', action='store_true',
                       help='Désactiver l\'intégration GPS/IMU via pymavlink')
    
    args = parser.parse_args()
    
    # Validation des paramètres
    if not (0 <= args.gain <= 20):
        print("Erreur: Le gain doit être entre 0 et 20 dB")
        return 1
    
    if not (0.1 <= args.mavlink_rate <= 50.0):
        print("Erreur: La fréquence MAVLink doit être entre 0.1 et 50.0 Hz")
        return 1
    
    # Créer et exécuter le programme
    sonar = DeltaTXiStoreData(
        ip_addr=args.ip,
        port=args.port,
        range_m=args.range,
        gain_db=args.gain,
        mavlink_connection=args.mavlink,
        enable_mavlink=not args.no_mavlink,
        mavlink_collection_rate_hz=args.mavlink_rate
    )
    
    sonar.run()
    return 0

if __name__ == "__main__":
    sys.exit(main())
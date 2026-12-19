# DeltaT_Xi_StoreData_pymavlink.py - Description détaillée

## Vue d'ensemble

`DeltaT_Xi_StoreData_pymavlink.py` est un programme Python avancé pour la communication avec les sonars multibeam Imagenex 837AXi/837BXi. Il intègre la collecte de données GPS et IMU via pymavlink pour une acquisition de données sonar complète et géoréférencée.

## Fonctionnalités principales

### 1. Communication sonar
- **Protocole TCP/IP** : Communication directe avec le sonar via socket TCP
- **Format de données** : Support du format IMXD/IMXU pour les commandes et données sonar
- **Configuration automatique** : Calcul automatique des paramètres (pulse length, filtre) selon la portée

### 2. Intégration GPS/IMU via pymavlink
- **Collecte continue** : Acquisition des données GPS et IMU à 5Hz par défaut
- **Thread-safe** : Collecte asynchrone des données via `PymavlinkDataCollector`
- **Données intégrées** : Incorporation des données GPS/IMU dans les fichiers IGX

### 3. Enregistrement de données
- **Format IGX** : Génération de fichiers IGX compatibles avec les logiciels Imagenex
- **Rotation automatique** : Rotation des fichiers à 1GB pour éviter les fichiers trop volumineux
- **Nommage automatique** : Génération automatique des noms de fichiers avec timestamp

## Architecture du code

### Classe principale : `DeltaTXiStoreData`

#### Initialisation
```python
def __init__(self, ip_addr="192.168.0.2", port=4040, range_m=100, gain_db=5, 
             mavlink_connection="udpin:0.0.0.0:9002", enable_mavlink=True, 
             mavlink_collection_rate_hz=5.0):
```

#### Paramètres de configuration
- **ip_addr** : Adresse IP du sonar (défaut: 192.168.0.2)
- **port** : Port TCP (défaut: 4040)
- **range_m** : Portée en mètres (1-250m)
- **gain_db** : Gain en dB (0-20)
- **mavlink_connection** : Connexion MAVLink (ex: "udpin:0.0.0.0:9002")
- **enable_mavlink** : Activation de l'intégration GPS/IMU
- **mavlink_collection_rate_hz** : Fréquence de collecte MAVLink

### Méthodes principales

#### 1. Configuration sonar
- `calc_auto_pulse_length(range_m)` : Calcul automatique de la longueur d'impulsion
- `get_filter_for_range(range_m)` : Sélection du filtre approprié
- `set_switches_imxd()` : Configuration des commutateurs sonar

#### 2. Communication réseau
- `send_tcp_sonar_switches_imxd()` : Envoi des commandes sonar
- `recv_tcp_sonar_data_imxu()` : Réception des données sonar

#### 3. Gestion des fichiers
- `make_auto_igx_file(new_session=True)` : Génération des noms de fichiers
- `open_record_file(new_session=True)` : Ouverture des fichiers d'enregistrement
- `rotate_file_if_needed()` : Rotation automatique des fichiers

#### 4. Intégration GPS/IMU
- `update_gps_imu_data()` : Mise à jour des données GPS/IMU depuis pymavlink
- `create_external_sensor_data()` : Création des données de capteurs externes

#### 5. Écriture des données
- `write_ping_to_file()` : Écriture complète des données de ping dans le fichier IGX

## Format des données IGX

### Structure du fichier IGX
1. **Header IGX** (2048 bytes) : Informations générales du ping
2. **Device Offsets** (1024 bytes) : Offsets des dispositifs
3. **Sonar Packets** : Données sonar brutes (format IMXD/IMXU)
4. **Internal Sensors** : Capteurs internes (0 bytes par défaut)
5. **External Sensors** : Capteurs externes (heading MAVLink)

### Données GPS/IMU intégrées
- **Latitude/Longitude** : Position GPS
- **Altitude** : Altitude GPS
- **Heading** : Cap du véhicule
- **Roll/Pitch** : Attitude du véhicule
- **Speed/Course** : Vitesse et direction
- **Capteurs externes** : Heading MAVLink dans la section External Sensors

## Utilisation

### Mode ligne de commande
```bash
python DeltaT_Xi_StoreData_pymavlink.py --ip 192.168.0.2 --range 100 --gain 10 --mavlink udpin:0.0.0.0:9002
```

### Mode GUI
```python
sonar = DeltaTXiStoreData(enable_mavlink=True)
sonar.run_with_gui(gui_instance)
```

### Paramètres de ligne de commande
- `--ip` : Adresse IP du sonar
- `--port` : Port TCP
- `--range` : Portée en mètres (1, 3, 5, 10, 20, 30, 40, 50, 60, 80, 100, 150, 200, 250)
- `--gain` : Gain en dB (0-20)
- `--mavlink` : Connexion MAVLink
- `--mavlink-rate` : Fréquence de collecte MAVLink (0.1-50.0 Hz)
- `--no-mavlink` : Désactiver l'intégration GPS/IMU

## Configuration

### Fichier DeltaT_Xi_StoreData.INI
```ini
[Settings]
IPAddress=192.168.0.2
Range=100
Gain=10
```

### Priorité des paramètres
1. **Paramètres CLI** : Priorité la plus élevée
2. **Fichier INI** : Valeurs par défaut si non spécifiées en CLI
3. **Valeurs par défaut** : Valeurs hardcodées dans le programme

## Dépendances

### Modules Python requis
- `socket` : Communication réseau
- `struct` : Manipulation de données binaires
- `datetime` : Gestion des timestamps
- `configparser` : Lecture des fichiers INI
- `pymavlink_data` : Collecte des données GPS/IMU (optionnel)

### Installation des dépendances
```bash
pip install pymavlink
```

## Gestion des erreurs

### Connexion réseau
- Timeout de 10 secondes pour les connexions TCP
- Gestion des erreurs de socket avec messages informatifs
- Reconnexion automatique en cas de déconnexion

### Intégration pymavlink
- Vérification de la disponibilité du module au démarrage
- Désactivation gracieuse si pymavlink n'est pas disponible
- Messages d'avertissement pour les erreurs de connexion MAVLink

### Gestion des fichiers
- Rotation automatique à 1GB pour éviter les fichiers trop volumineux
- Gestion des erreurs d'écriture avec messages détaillés
- Fermeture propre des fichiers en cas d'erreur

## Logs et monitoring

### Informations affichées
- **Statut de connexion** : État de la connexion sonar et MAVLink
- **Données de ping** : Numéro de ping, taille des données
- **Informations GPS/IMU** : Position, attitude, âge des données
- **Gestion des fichiers** : Ouverture, rotation, fermeture des fichiers

### Format des logs
```
Ping #123 enregistré - 2048 kbytes (fichier: 45.2 MB) (GPS: 48.8566, 2.3522, Alt: 100.5m) [GPS âge: 0.123s, IMU âge: 0.045s @ 5.0Hz] [Capteur externe: Heading 180.5°, 36 bytes]
```

## Performance

### Optimisations
- **Buffers pré-alloués** : Réutilisation des buffers pour éviter les allocations
- **Collecte asynchrone** : Données GPS/IMU collectées en arrière-plan
- **Écriture optimisée** : Écriture directe des buffers sans conversions inutiles

### Limitations
- **Fréquence de ping** : Limitée par la capacité du sonar (typiquement 1-10 Hz)
- **Taille des fichiers** : Rotation automatique à 1GB
- **Mémoire** : Utilisation de buffers fixes pour éviter les fuites mémoire

## Compatibilité

### Sonars supportés
- **837AXi** : Sonar multibeam Imagenex
- **837BXi** : Sonar multibeam Imagenex

### Formats de données
- **IMXD** : Format de commande sonar
- **IMXU** : Format de données sonar
- **IGX** : Format de fichier d'enregistrement

### Systèmes d'exploitation
- **Windows** : Testé et fonctionnel
- **Linux** : Compatible (dépendances Python requises)
- **macOS** : Compatible (dépendances Python requises)

## Version et historique

### Version actuelle : v1.02
- **v1.02** : Remplacement de mavlink2rest par pymavlink
- **v1.01** : Ajout de l'intégration GPS et IMU via mavlink2rest
- **v1.00** : Version initiale Python

### Auteur
Christophe Giltat - Imagenex Technology Corp.

## Support et maintenance

### Dépannage courant
1. **Connexion sonar** : Vérifier l'adresse IP et le port
2. **Intégration MAVLink** : Vérifier la connexion MAVLink et les permissions réseau
3. **Fichiers IGX** : Vérifier les permissions d'écriture dans le répertoire

### Ressources supplémentaires
- Documentation Imagenex IGX Raw Sonar Data File Format
- Documentation pymavlink
- Manuel utilisateur 837AXi/837BXi

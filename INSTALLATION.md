# Guide d'installation - DeltaT_Xi_StoreData_pymavlink

## Prérequis

### Système d'exploitation
- **Windows** : Windows 10/11 (testé)
- **Linux** : Ubuntu 18.04+, Debian 10+, CentOS 7+ (compatible)
- **macOS** : macOS 10.14+ (compatible)

### Python
- **Version** : Python 3.7 ou supérieur
- **Vérification** : `python --version` ou `python3 --version`

### Accès réseau
- **Sonar** : Accès réseau à l'adresse IP du sonar (défaut: 192.168.0.2:4040)
- **MAVLink** : Port UDP pour la réception des données MAVLink (défaut: 9002)

## Installation

### 1. Installation de Python (si nécessaire)

#### Windows
```bash
# Télécharger depuis python.org ou utiliser winget
winget install Python.Python.3.11
```

#### Linux
```bash
# Ubuntu/Debian
sudo apt update
sudo apt install python3 python3-pip

# CentOS/RHEL
sudo yum install python3 python3-pip
```

#### macOS
```bash
# Utiliser Homebrew
brew install python3
```

### 2. Installation des dépendances

```bash


# Installer les dépendances Python
pip install -r requirements.txt

# Ou installer pymavlink directement
pip install pymavlink>=2.4.37
```

### 3. Vérification de l'installation

```bash
# Tester l'import de pymavlink
python -c "import pymavlink; print('pymavlink installé avec succès')"

# Tester l'import du module principal
python -c "import DeltaT_Xi_StoreData_pymavlink; print('Module principal importé avec succès')"
```

## Configuration

### 1. Configuration du sonar

#### Vérifier l'adresse IP du sonar
- **Défaut** : 192.168.0.2
- **Port** : 4040
- **Test de connectivité** : `ping 192.168.0.2`

#### Modifier la configuration (optionnel)
Éditer le fichier `DeltaT_Xi_StoreData.INI` :
```ini
[Settings]
IPAddress=192.168.0.2
Range=100
Gain=10
```

### 2. Configuration MAVLink (optionnel)

#### Connexion MAVLink
- **Format** : `udpin:0.0.0.0:9002` (réception UDP)
- **Format** : `tcpin:0.0.0.0:5760` (réception TCP)
- **Format** : `serial:/dev/ttyUSB0:115200` (connexion série)

#### Test de la connexion MAVLink
```bash
# Utiliser mavlink-router ou similaire pour tester
python -c "
from pymavlink import mavutil
try:
    connection = mavutil.mavlink_connection('udpin:0.0.0.0:9002', timeout=5)
    print('Connexion MAVLink réussie')
except:
    print('Connexion MAVLink échouée')
"
```

## Utilisation

### 1. Mode ligne de commande

#### Utilisation de base
```bash
python DeltaT_Xi_StoreData_pymavlink.py
```

#### Avec paramètres personnalisés
```bash
python DeltaT_Xi_StoreData_pymavlink.py --ip 192.168.0.2 --range 100 --gain 10 --mavlink udpin:0.0.0.0:9002
```

#### Sans intégration GPS/IMU
```bash
python DeltaT_Xi_StoreData_pymavlink.py --no-mavlink
```

### 2. Mode GUI (si disponible)

```bash
# Lancer l'interface graphique
python DeltaT_Xi_GUI_pymavlink.py
```

## Dépannage

### Problèmes courants

#### 1. Erreur de connexion sonar
```
Erreur: [Errno 10061] No connection could be made because the target machine actively refused it
```
**Solution** :
- Vérifier l'adresse IP du sonar
- Vérifier que le sonar est allumé et connecté au réseau
- Vérifier les paramètres de pare-feu

#### 2. Erreur pymavlink
```
Warning: pymavlink not available. GPS/IMU integration disabled.
```
**Solution** :
```bash
pip install pymavlink>=2.4.37
```

#### 3. Erreur de permissions de fichier
```
Erreur lors de l'ouverture du fichier: Permission denied
```
**Solution** :
- Vérifier les permissions d'écriture dans le répertoire
- Exécuter en tant qu'administrateur si nécessaire

#### 4. Erreur de port MAVLink
```
Warning: Failed to connect to MAVLink at udpin:0.0.0.0:9002
```
**Solution** :
- Vérifier que le port UDP 9002 n'est pas utilisé par un autre processus
- Vérifier les paramètres de pare-feu
- Tester avec une autre connexion MAVLink

### Logs et debugging

#### Activer les logs détaillés
```bash
# Rediriger la sortie vers un fichier
python DeltaT_Xi_StoreData_pymavlink.py > log.txt 2>&1
```

#### Vérifier les fichiers générés
```bash
# Lister les fichiers IGX créés
ls -la *.IGX
```

## Support

### Ressources
- **Documentation** : `README_DeltaT_Xi_StoreData_pymavlink.md`
- **Code source** : `DeltaT_Xi_StoreData_pymavlink.py`
- **Configuration** : `DeltaT_Xi_StoreData.INI`

### Contact
- **Auteur** : Christophe Giltat - Imagenex Technology Corp.
- **Support** : Consulter la documentation Imagenex pour les sonars 837AXi/837BXi

### Mise à jour
```bash
# Mettre à jour pymavlink
pip install --upgrade pymavlink
```

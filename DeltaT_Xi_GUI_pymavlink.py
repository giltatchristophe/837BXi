#!/usr/bin/env python3
"""
DeltaT_Xi_GUI_pymavlink.py - Interface graphique pour DeltaT Xi StoreData
Interface professionnelle pour la communication avec le sonar multibeam 837AXi/837BXi

v1.02 - Mise à jour pour utiliser pymavlink au lieu de mavlink2rest
v1.01 - Interface graphique initiale
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import threading
import time
import os
import sys
from pathlib import Path

# Importer notre classe DeltaTXiStoreData (version pymavlink)
try:
    from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData
    PYMAVLINK_AVAILABLE = True
    print("Interface GUI: Intégration pymavlink disponible")
except ImportError:
    try:
        from DeltaT_Xi_StoreData import DeltaTXiStoreData
        PYMAVLINK_AVAILABLE = False
        print("Interface GUI: Fallback vers DeltaT_Xi_StoreData.py (sans pymavlink)")
    except ImportError:
        print("Erreur: Aucun module DeltaT_Xi_StoreData trouvé")
        sys.exit(1)

class DeltaTXiGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("DeltaT Xi StoreData - Interface de Contrôle (pymavlink)")
        self.root.geometry("800x650")
        self.root.resizable(True, True)
        
        # Variables de contrôle
        self.sonar = None
        self.is_running = False
        self.thread = None
        
        # Variables tkinter
        self.ip_var = tk.StringVar(value="192.168.0.2")
        self.port_var = tk.StringVar(value="4040")
        self.range_var = tk.StringVar(value="100")
        self.gain_var = tk.StringVar(value="10")
        self.export_path_var = tk.StringVar(value=os.path.expanduser("~/MBES"))
        self.mavlink_connection_var = tk.StringVar(value="udpin:0.0.0.0:9002")
        self.enable_mavlink_var = tk.BooleanVar(value=True)
        
        # Configuration du style
        self.setup_styles()
        
        # Créer l'interface
        self.create_widgets()
        
        # Charger la configuration
        self.load_config()
        
        # Démarrer le thread de mise à jour
        self.update_thread = threading.Thread(target=self.update_status, daemon=True)
        self.update_thread.start()

    def setup_styles(self):
        """Configure les styles de l'interface"""
        style = ttk.Style()
        
        # Configuration des couleurs
        style.configure('Title.TLabel', font=('Arial', 16, 'bold'))
        style.configure('Header.TLabel', font=('Arial', 12, 'bold'))
        style.configure('Status.TLabel', font=('Arial', 10))
        
        # Configuration des boutons
        style.configure('Start.TButton', background='green', foreground='white')
        style.configure('Stop.TButton', background='red', foreground='white')
        
        # Configuration des statuts
        style.configure('StatusGood.TLabel', foreground='green')
        style.configure('StatusWarning.TLabel', foreground='orange')
        style.configure('StatusError.TLabel', foreground='red')

    def create_widgets(self):
        """Crée tous les widgets de l'interface"""
        # Frame principal
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configuration du grid
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        
        # Titre
        title_label = ttk.Label(main_frame, text="DeltaT Xi StoreData - Interface de Contrôle", style='Title.TLabel')
        title_label.grid(row=0, column=0, columnspan=3, pady=(0, 20))
        
        # Frame de configuration
        config_frame = ttk.LabelFrame(main_frame, text="Configuration", padding="10")
        config_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 10))
        config_frame.columnconfigure(1, weight=1)
        
        # Configuration sonar
        ttk.Label(config_frame, text="IP Sonar:", style='Header.TLabel').grid(row=0, column=0, sticky=tk.W, pady=2)
        ttk.Entry(config_frame, textvariable=self.ip_var, width=15).grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(10, 0), pady=2)
        
        ttk.Label(config_frame, text="Port:", style='Header.TLabel').grid(row=1, column=0, sticky=tk.W, pady=2)
        ttk.Entry(config_frame, textvariable=self.port_var, width=15).grid(row=1, column=1, sticky=(tk.W, tk.E), padx=(10, 0), pady=2)
        
        ttk.Label(config_frame, text="Portée (m):", style='Header.TLabel').grid(row=2, column=0, sticky=tk.W, pady=2)
        ttk.Entry(config_frame, textvariable=self.range_var, width=15).grid(row=2, column=1, sticky=(tk.W, tk.E), padx=(10, 0), pady=2)
        
        ttk.Label(config_frame, text="Gain (dB):", style='Header.TLabel').grid(row=3, column=0, sticky=tk.W, pady=2)
        ttk.Entry(config_frame, textvariable=self.gain_var, width=15).grid(row=3, column=1, sticky=(tk.W, tk.E), padx=(10, 0), pady=2)
        
        # Configuration GPS/IMU
        gps_frame = ttk.LabelFrame(main_frame, text="GPS/IMU (pymavlink)", padding="10")
        gps_frame.grid(row=2, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 10))
        gps_frame.columnconfigure(1, weight=1)
        
        ttk.Label(gps_frame, text="Connexion MAVLink:", style='Header.TLabel').grid(row=0, column=0, sticky=tk.W, pady=2)
        ttk.Entry(gps_frame, textvariable=self.mavlink_connection_var, width=25).grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(10, 0), pady=2)
        
        ttk.Label(gps_frame, text="Statut MAVLink:", style='Header.TLabel').grid(row=1, column=0, sticky=tk.W, pady=2)
        self.mavlink_status_label = ttk.Label(gps_frame, text="Non testé", style='Status.TLabel')
        self.mavlink_status_label.grid(row=1, column=2, padx=(10, 0), pady=2)
        
        ttk.Checkbutton(gps_frame, text="Activer GPS/IMU", variable=self.enable_mavlink_var).grid(row=2, column=0, sticky=tk.W, pady=2)
        test_mavlink_button = ttk.Button(gps_frame, text="Tester Connexion", command=self.test_mavlink_connection)
        test_mavlink_button.grid(row=2, column=1, sticky=(tk.W, tk.E), padx=(10, 0), pady=2)
        
        # Configuration export
        export_frame = ttk.LabelFrame(main_frame, text="Export", padding="10")
        export_frame.grid(row=3, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 10))
        export_frame.columnconfigure(1, weight=1)
        
        ttk.Label(export_frame, text="Dossier d'export:", style='Header.TLabel').grid(row=0, column=0, sticky=tk.W, pady=2)
        ttk.Entry(export_frame, textvariable=self.export_path_var, width=40).grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(10, 0), pady=2)
        ttk.Button(export_frame, text="Parcourir", command=self.browse_export_path).grid(row=0, column=2, padx=(10, 0), pady=2)
        
        # Contrôles
        control_frame = ttk.Frame(main_frame)
        control_frame.grid(row=4, column=0, columnspan=3, pady=10)
        
        self.start_button = ttk.Button(control_frame, text="Démarrer Acquisition", command=self.start_acquisition, style='Start.TButton')
        self.start_button.pack(side=tk.LEFT, padx=(0, 10))
        
        self.stop_button = ttk.Button(control_frame, text="Arrêter", command=self.stop_acquisition, style='Stop.TButton', state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=(0, 10))
        
        save_config_button = ttk.Button(control_frame, text="Sauvegarder Configuration", command=self.save_config)
        save_config_button.pack(side=tk.LEFT)
        
        # Statut
        status_frame = ttk.LabelFrame(main_frame, text="Statut", padding="10")
        status_frame.grid(row=5, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 10))
        status_frame.columnconfigure(1, weight=1)
        
        ttk.Label(status_frame, text="Connexion sonar:", style='Header.TLabel').grid(row=0, column=0, sticky=tk.W, pady=2)
        self.connection_label = ttk.Label(status_frame, text="Non connecté", style='Status.TLabel')
        self.connection_label.grid(row=0, column=1, sticky=tk.W, padx=(10, 0), pady=2)
        
        ttk.Label(status_frame, text="Acquisition:", style='Header.TLabel').grid(row=1, column=0, sticky=tk.W, pady=2)
        self.acquisition_label = ttk.Label(status_frame, text="Arrêtée", style='Status.TLabel')
        self.acquisition_label.grid(row=1, column=1, sticky=tk.W, padx=(10, 0), pady=2)
        
        # Log
        log_frame = ttk.LabelFrame(main_frame, text="Journal d'activité", padding="10")
        log_frame.grid(row=6, column=0, columnspan=3, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 10))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=15, width=80)
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configuration du grid pour le log
        main_frame.rowconfigure(6, weight=1)
        
        # Bouton de fermeture
        close_button = ttk.Button(main_frame, text="Fermer", command=self.on_closing)
        close_button.grid(row=7, column=0, columnspan=3, pady=(10, 0))

    def test_mavlink_connection(self):
        """Teste la connexion MAVLink dans un thread séparé"""
        if not self.enable_mavlink_var.get():
            messagebox.showwarning("Attention", "GPS/IMU est désactivé")
            return
        
        # Désactiver le bouton pendant le test
        test_button = self.root.focus_get()
        if hasattr(test_button, 'configure'):
            test_button.configure(state='disabled')
        
        def test_connection():
            try:
                # Créer une instance temporaire pour tester
                test_sonar = DeltaTXiStoreData(
                    mavlink_connection=self.mavlink_connection_var.get(),
                    enable_mavlink=True
                )
                
                if test_sonar.pymavlink_collector and test_sonar.pymavlink_collector.is_connected():
                    self.root.after(0, lambda: self.mavlink_status_label.config(
                        text="Connexion OK", style='StatusGood.TLabel'))
                    self.root.after(0, lambda: messagebox.showinfo("Succès", "Connexion MAVLink établie avec succès"))
                else:
                    self.root.after(0, lambda: self.mavlink_status_label.config(
                        text="Échec connexion", style='StatusError.TLabel'))
                    self.root.after(0, lambda: messagebox.showerror("Erreur", "Impossible d'établir la connexion MAVLink"))
                
            except Exception as e:
                self.root.after(0, lambda: self.mavlink_status_label.config(
                    text=f"Erreur: {str(e)[:20]}", style='StatusError.TLabel'))
                self.root.after(0, lambda: messagebox.showerror("Erreur", f"Erreur lors du test: {e}"))
            
            finally:
                # Réactiver le bouton
                if hasattr(test_button, 'configure'):
                    self.root.after(0, lambda: test_button.configure(state='normal'))
        
        # Lancer le test dans un thread
        test_thread = threading.Thread(target=test_connection, daemon=True)
        test_thread.start()

    def browse_export_path(self):
        """Ouvre un dialogue pour choisir le dossier d'export"""
        path = filedialog.askdirectory(initialdir=self.export_path_var.get())
        if path:
            self.export_path_var.set(path)

    def log_message(self, message):
        """Ajoute un message au journal"""
        timestamp = time.strftime("%H:%M:%S")
        log_entry = f"[{timestamp}] {message}\n"
        
        # Mettre à jour le log dans le thread principal
        self.root.after(0, self._update_log, log_entry)

    def _update_log(self, message):
        """Met à jour le journal (appelé dans le thread principal)"""
        self.log_text.insert(tk.END, message)
        self.log_text.see(tk.END)

    def update_status(self):
        """Met à jour le statut en continu"""
        while True:
            if self.is_running and self.sonar:
                # Mettre à jour le statut de la connexion sonar
                if hasattr(self.sonar, 'sock') and self.sonar.sock:
                    self.root.after(0, lambda: self.connection_label.config(text="Sonar connecté"))
                else:
                    self.root.after(0, lambda: self.connection_label.config(text="Sonar non connecté"))
                
                # Mettre à jour le statut MAVLink
                if self.enable_mavlink_var.get() and hasattr(self.sonar, 'pymavlink_collector'):
                    if self.sonar.pymavlink_collector and self.sonar.pymavlink_collector.is_connected():
                        self.root.after(0, lambda: self.mavlink_status_label.config(
                            text="MAVLink actif", style='StatusGood.TLabel'))
                    else:
                        self.root.after(0, lambda: self.mavlink_status_label.config(
                            text="MAVLink inactif", style='StatusError.TLabel'))
            else:
                self.root.after(0, lambda: self.connection_label.config(text="Non connecté"))
            
            # Pas de délai - mise à jour aussi rapide que possible
            # time.sleep(1)  # SUPPRIMÉ pour accélérer la réactivité

    def start_acquisition(self):
        """Démarre l'acquisition"""
        if self.is_running:
            return
        
        try:
            # Créer l'instance sonar
            self.sonar = DeltaTXiStoreData(
                ip_addr=self.ip_var.get(),
                port=int(self.port_var.get()),
                range_m=int(self.range_var.get()),
                gain_db=int(self.gain_var.get()),
                mavlink_connection=self.mavlink_connection_var.get(),
                enable_mavlink=self.enable_mavlink_var.get()
            )
            
            # Démarrer l'acquisition dans un thread
            self.is_running = True
            self.thread = threading.Thread(target=self.acquisition_thread, daemon=True)
            self.thread.start()
            
            # Mettre à jour l'interface
            self.start_button.config(state=tk.DISABLED)
            self.stop_button.config(state=tk.NORMAL)
            self.acquisition_label.config(text="En cours...")
            
            self.log_message("Acquisition démarrée")
            
        except Exception as e:
            messagebox.showerror("Erreur", f"Erreur lors du démarrage: {e}")
            self.log_message(f"Erreur: {e}")

    def stop_acquisition(self):
        """Arrête l'acquisition"""
        if not self.is_running:
            return
        
        self.is_running = False
        
        # Arrêter le sonar
        if self.sonar:
            try:
                # Fermer le fichier d'enregistrement
                if hasattr(self.sonar, 'close_record_file'):
                    self.sonar.close_record_file()
            except Exception as e:
                self.log_message(f"Erreur lors de l'arrêt: {e}")
        
        # Mettre à jour l'interface
        self.start_button.config(state=tk.NORMAL)
        self.stop_button.config(state=tk.DISABLED)
        self.acquisition_label.config(text="Arrêtée")
        self.connection_label.config(text="Non connecté")
        
        self.log_message("Acquisition arrêtée")

    def acquisition_thread(self):
        """Thread d'acquisition"""
        try:
            # Changer le répertoire de travail
            os.chdir(self.export_path_var.get())
            
            # Lancer l'acquisition
            self.sonar.run_with_gui(self)
            
        except Exception as e:
            self.log_message(f"Erreur dans le thread d'acquisition: {e}")
            self.root.after(0, lambda: self.stop_acquisition())

    def load_config(self):
        """Charge la configuration depuis le fichier INI"""
        config_file = "DeltaT_Xi_GUI.ini"
        if os.path.exists(config_file):
            try:
                import configparser
                config = configparser.ConfigParser()
                config.read(config_file)
                
                if 'Settings' in config:
                    self.ip_var.set(config.get('Settings', 'IPAddress', fallback=self.ip_var.get()))
                    self.port_var.set(config.get('Settings', 'Port', fallback=self.port_var.get()))
                    self.range_var.set(config.get('Settings', 'Range', fallback=self.range_var.get()))
                    self.gain_var.set(config.get('Settings', 'Gain', fallback=self.gain_var.get()))
                    self.export_path_var.set(config.get('Settings', 'ExportPath', fallback=self.export_path_var.get()))
                    self.mavlink_connection_var.set(config.get('Settings', 'MavlinkConnection', fallback=self.mavlink_connection_var.get()))
                    self.enable_mavlink_var.set(config.getboolean('Settings', 'EnableMavlink', fallback=self.enable_mavlink_var.get()))
                
                self.log_message("Configuration chargée")
            except Exception as e:
                self.log_message(f"Erreur lors du chargement de la configuration: {e}")

    def save_config(self):
        """Sauvegarde la configuration dans le fichier INI"""
        try:
            import configparser
            config = configparser.ConfigParser()
            config['Settings'] = {
                'IPAddress': self.ip_var.get(),
                'Port': self.port_var.get(),
                'Range': self.range_var.get(),
                'Gain': self.gain_var.get(),
                'ExportPath': self.export_path_var.get(),
                'MavlinkConnection': self.mavlink_connection_var.get(),
                'EnableMavlink': str(self.enable_mavlink_var.get())
            }
            
            with open("DeltaT_Xi_GUI.ini", 'w') as configfile:
                config.write(configfile)
            
            self.log_message("Configuration sauvegardée dans DeltaT_Xi_GUI.ini")
            messagebox.showinfo("Succès", "Configuration sauvegardée avec succès !")
            
        except Exception as e:
            error_msg = f"Erreur lors de la sauvegarde: {e}"
            self.log_message(error_msg)
            messagebox.showerror("Erreur", error_msg)

    def on_closing(self):
        """Gère la fermeture de l'application"""
        if self.is_running:
            if messagebox.askyesno("Confirmation", "L'acquisition est en cours. Voulez-vous vraiment arrêter ?"):
                self.stop_acquisition()
            else:
                return
        
        # Sauvegarder la configuration
        self.save_config()
        
        # Fermer l'application
        self.root.quit()

def main():
    """Fonction principale"""
    root = tk.Tk()
    app = DeltaTXiGUI(root)
    
    # Gérer la fermeture de la fenêtre
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    
    # Lancer l'interface
    root.mainloop()

if __name__ == "__main__":
    main()

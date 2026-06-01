import os
import sys

if "--speak" in sys.argv:
    try:
        idx = sys.argv.index("--speak")
        texto_a_hablar = " ".join(sys.argv[idx + 1:])
        from hablar import hablar
        hablar(texto_a_hablar)
    except Exception as e:
        print(f"Error en el trabajador de voz: {e}")
    sys.exit(0)

import datetime
import threading
import subprocess
import webbrowser
import urllib.parse
import urllib.request
import re
import webview
from flask import Flask, request, jsonify, render_template
from flask_cors import CORS

# Cargar variables de entorno desde el archivo .env
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Intentar importar dependencias de voz locales para la escucha en segundo plano
try:
    import speech_recognition as sr
    import pyttsx3
    VOZ_DISPONIBLE = True
except ImportError:
    VOZ_DISPONIBLE = False

import json
from whatsapp_helper import WhatsAppBot

class ControlVolumen:
    _volumen = None
    _muted_original = False
    _com_inicializado = False
    _actualmente_silenciado = False

    @staticmethod
    def inicializar():
        try:
            import comtypes
            from comtypes.client import CreateObject
            from comtypes import GUID
            
            # Inicializar COM
            import ctypes
            ctypes.windll.ole32.CoInitialize(None)
            ControlVolumen._com_inicializado = True
            
            # IID y CLSID
            IID_IMMDeviceEnumerator = GUID("{A95664D2-9614-4F35-A74E-DE8F191B97D0}")
            CLSID_MMDeviceEnumerator = GUID("{BCDE0359-D626-508A-B876-259687AB7E10}")
            IID_IAudioEndpointVolume = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
            
            # Definir interfaces localmente para evitar dependencias
            class IMMDeviceEnumerator(comtypes.IUnknown):
                _iid_ = IID_IMMDeviceEnumerator
                _methods_ = [
                    comtypes.COMMETHOD([], comtypes.HRESULT, "EnumAudioEndpoints",
                                       ([], comtypes.c_int), ([], comtypes.c_ulong), ([], comtypes.POINTER(comtypes.c_void_p))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "GetDefaultAudioEndpoint",
                                       ([], comtypes.c_int), ([], comtypes.c_int), ([], comtypes.POINTER(comtypes.c_void_p))),
                ]
                
            class IMMDevice(comtypes.IUnknown):
                _iid_ = GUID("{D66606E7-2774-40E2-85F7-1B856E3F4346}")
                _methods_ = [
                    comtypes.COMMETHOD([], comtypes.HRESULT, "Activate",
                                       ([], comtypes.POINTER(GUID)), ([], comtypes.c_ulong), ([], comtypes.c_void_p), ([], comtypes.POINTER(comtypes.c_void_p))),
                ]
                
            class IAudioEndpointVolume(comtypes.IUnknown):
                _iid_ = IID_IAudioEndpointVolume
                _methods_ = [
                    comtypes.COMMETHOD([], comtypes.HRESULT, "RegisterControlChangeNotify", ([], comtypes.c_void_p)),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "UnregisterControlChangeNotify", ([], comtypes.c_void_p)),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "GetChannelCount", ([], comtypes.POINTER(comtypes.c_ulong))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "SetMasterVolumeLevel", ([], comtypes.c_float), ([], comtypes.POINTER(GUID))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "SetMasterVolumeLevelScalar", ([], comtypes.c_float), ([], comtypes.POINTER(GUID))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "GetMasterVolumeLevel", ([], comtypes.POINTER(comtypes.c_float))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "GetMasterVolumeLevelScalar", ([], comtypes.POINTER(comtypes.c_float))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "SetChannelVolumeLevel", ([], comtypes.c_ulong), ([], comtypes.c_float), ([], comtypes.POINTER(GUID))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "SetChannelVolumeLevelScalar", ([], comtypes.c_ulong), ([], comtypes.c_float), ([], comtypes.POINTER(GUID))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "GetChannelVolumeLevel", ([], comtypes.c_ulong), ([], comtypes.POINTER(comtypes.c_float))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "GetChannelVolumeLevelScalar", ([], comtypes.c_ulong), ([], comtypes.POINTER(comtypes.c_float))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "SetMute", ([], comtypes.c_long), ([], comtypes.POINTER(GUID))),
                    comtypes.COMMETHOD([], comtypes.HRESULT, "GetMute", ([], comtypes.POINTER(comtypes.c_long)))
                ]
                
            enumerator = CreateObject(CLSID_MMDeviceEnumerator, interface=IMMDeviceEnumerator)
            device_ptr = comtypes.c_void_p()
            enumerator.GetDefaultAudioEndpoint(0, 0, comtypes.byref(device_ptr))
            device = comtypes.cast(device_ptr, comtypes.POINTER(IMMDevice))
            volume_ptr = comtypes.c_void_p()
            device.Activate(IID_IAudioEndpointVolume, 23, None, comtypes.byref(volume_ptr))
            ControlVolumen._volumen = comtypes.cast(volume_ptr, comtypes.POINTER(IAudioEndpointVolume))
            
            # Consultar y almacenar el estado original de silencio
            muted = comtypes.c_long()
            ControlVolumen._volumen.GetMute(comtypes.byref(muted))
            ControlVolumen._muted_original = bool(muted.value)
            ControlVolumen._actualmente_silenciado = bool(muted.value)
            print(f"[Volumen COM] Inicializado con éxito. Muted original: {ControlVolumen._muted_original}")
        except Exception as e:
            print(f"[Volumen COM] Error de inicialización: {e}")
            ControlVolumen._volumen = None
            ControlVolumen._actualmente_silenciado = False
            ControlVolumen._muted_original = False

    @staticmethod
    def silenciar(mute=True):
        if ControlVolumen._volumen:
            try:
                if mute:
                    import comtypes
                    muted = comtypes.c_long()
                    ControlVolumen._volumen.GetMute(comtypes.byref(muted))
                    ControlVolumen._muted_original = bool(muted.value)
                ControlVolumen._volumen.SetMute(1 if mute else 0, None)
                ControlVolumen._actualmente_silenciado = mute
                print(f"[Volumen COM] Mute cambiado a: {mute}")
                return True
            except Exception as e:
                print(f"[Volumen COM] Error al aplicar SetMute: {e}")
                
        # FALLBACK: Usar simulación de tecla si COM falla o no está disponible
        if ControlVolumen._actualmente_silenciado == mute:
            # Ya está en el estado deseado, no hacer nada
            return True
            
        try:
            import ctypes
            VK_VOLUME_MUTE = 0xAD
            ctypes.windll.user32.keybd_event(VK_VOLUME_MUTE, 0, 0, 0)
            ctypes.windll.user32.keybd_event(VK_VOLUME_MUTE, 0, 2, 0)
            ControlVolumen._actualmente_silenciado = mute
            print(f"[Volumen Fallback] Tecla MUTE enviada al sistema. Mute establecido a: {mute}")
            return True
        except Exception as e:
            print(f"[Volumen Fallback] Error al enviar tecla MUTE: {e}")
            return False

    @staticmethod
    def restaurar():
        if ControlVolumen._volumen:
            try:
                ControlVolumen._volumen.SetMute(1 if ControlVolumen._muted_original else 0, None)
                ControlVolumen._actualmente_silenciado = ControlVolumen._muted_original
                print(f"[Volumen COM] Volumen restaurado a su estado original: {ControlVolumen._muted_original}")
                return True
            except Exception as e:
                print(f"[Volumen COM] Error al restaurar volumen: {e}")
                return ControlVolumen.silenciar(ControlVolumen._muted_original)
        else:
            return ControlVolumen.silenciar(ControlVolumen._muted_original)

def obtener_respuesta_web(consulta):
    """Obtiene una respuesta o fragmento descriptivo sobre una consulta buscando en Google y como fallback en la API de Wikipedia"""
    query = urllib.parse.quote(consulta)
    url = f"https://www.google.com/search?q={query}"
    # User-agent de navegador de escritorio común
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as response:
            html = response.read().decode('utf-8', errors='ignore')
            
        # 1. Buscar en Caja de Respuesta Directa (Featured Snippet / Google Answer)
        patrones_respuesta = [
            r'<div[^>]*class="[^"]*hgKElc[^"]*"[^>]*>(.*?)</div>',
            r'<span[^>]*class="[^"]*Z0LcW[^"]*"[^>]*>(.*?)</span>',
            r'<div[^>]*class="[^"]*w39O2d[^"]*"[^>]*>(.*?)</div>',
        ]
        
        for pat in patrones_respuesta:
            match = re.search(pat, html, re.DOTALL)
            if match:
                clean_text = re.sub(r'<[^>]+>', '', match.group(1)).strip()
                if clean_text:
                    return clean_text
                    
        # 2. Buscar en Snippets orgánicos principales (clase VwiC3b)
        snippets = re.findall(r'<div[^>]*class="[^"]*VwiC3b[^"]*"[^>]*>(.*?)</div>', html, re.DOTALL)
        if snippets:
            clean_text = re.sub(r'<[^>]+>', '', snippets[0]).strip()
            if clean_text:
                return clean_text
                
        # 3. Buscar en descripciones secundarias (clase MUwGCc)
        MUwGCc_matches = re.findall(r'<div[^>]*class="[^"]*MUwGCc[^"]*"[^>]*>(.*?)</div>', html, re.DOTALL)
        if MUwGCc_matches:
            clean_text = re.sub(r'<[^>]+>', '', MUwGCc_matches[0]).strip()
            if clean_text:
                return clean_text
                
    except Exception as e:
        print(f"[Error Google Scraper]: {e}")
        
    # FALLBACK A WIKIPEDIA API si Google falla (por captchas en servidores, etc.)
    try:
        # Limpiar palabras de parada comunes en español para buscar en Wikipedia
        consulta_limpia = re.sub(r'\b(quien|quién|que|qué|es|son|un|una|el|la|los|las|busca|buscar|investiga|sobre|de|en|google|wikipedia)\b', '', consulta, flags=re.IGNORECASE)
        consulta_limpia = re.sub(r'\s+', ' ', consulta_limpia).strip()
        if not consulta_limpia:
            consulta_limpia = consulta
            
        wiki_query = urllib.parse.quote(consulta_limpia)
        wiki_search_url = f"https://es.wikipedia.org/w/api.php?action=query&format=json&list=search&srsearch={wiki_query}&utf8=1&srlimit=3"
        wiki_headers = {'User-Agent': 'JarvisVirtualAssistant/1.0 (jorge@example.com)'}
        
        req_wiki = urllib.request.Request(wiki_search_url, headers=wiki_headers)
        with urllib.request.urlopen(req_wiki, timeout=4) as response:
            search_data = json.loads(response.read().decode('utf-8'))
            
        results = search_data.get("query", {}).get("search", [])
        if results:
            page_title = results[0]["title"]
            page_title_encoded = urllib.parse.quote(page_title.replace(" ", "_"))
            summary_url = f"https://es.wikipedia.org/api/rest_v1/page/summary/{page_title_encoded}"
            
            req_sum = urllib.request.Request(summary_url, headers=wiki_headers)
            with urllib.request.urlopen(req_sum, timeout=4) as response_sum:
                summary_data = json.loads(response_sum.read().decode('utf-8'))
                
            extract = summary_data.get("extract", "")
            if extract:
                return extract
                
            # Snippet fallback
            snippet = results[0].get("snippet", "")
            return re.sub(r'<[^>]+>', '', snippet).strip()
    except Exception as e:
        print(f"[Error Wikipedia Fallback]: {e}")
        
    return None

def cargar_base_datos():
    ruta_db = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jarvis_db.json")
    if os.path.exists(ruta_db):
        try:
            with open(ruta_db, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def guardar_base_datos(datos):
    ruta_db = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jarvis_db.json")
    try:
        with open(ruta_db, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=4)
    except Exception:
        pass

def obtener_nombre_usuario():
    # El usuario desea que Jarvis se dirija a él como "señor" en lugar de por su nombre
    return "señor"

# 1. Variables globales del estado de Jarvis
window = None
hwnd_jarvis = None      # HWND de la ventana flotante de Jarvis para control robusto vía Win32
current_state = "idle"  # idle, listening, processing, speaking
current_msg = "Sistemas en línea."
motor_voz = None

# Lista global unificada de variantes fonéticas y homófonos de "Jarvis" en español
WAKE_WORDS = [
    "jarvis", "harbi", "harbis", "jarbi", "jarbis", "harvis", "yarvis", "yarbiz", 
    "gervis", "gervi", "arbi", "arvis", "albi", "alvis", "ya ves", "llaves", 
    "yavis", "llavis", "harvey", "service", "servis", "javi", "charlie", "charly", 
    "yaris", "travis", "darvis", "gavis", "galbis", "yarve", "yarves", "yabiz", 
    "yabi", "avis", "abis", "arby", "arbys", "jardines", "jaros", "cabes", "jar",
    "jerry", "jeri", "herby", "herbi", "yarbi", "yari", "yalis", "llari", "llaris",
    "xavi", "geri", "gery", "servi", "chevis", "cheves", "yabis", "larvis", "tarvis"
]

def hablar_backend(texto):
    """Función síncrona para que Jarvis hable usando un subproceso para evitar bloqueos del GIL y COM"""
    global current_state, current_msg
    print(f"[Jarvis Habla]: {texto}")
    ControlVolumen.restaurar()
    try:
        if getattr(sys, 'frozen', False):
            # Si es la aplicación compilada, nos llamamos a nosotros mismos con la bandera --speak
            subprocess.run([sys.executable, "--speak", texto], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            # Si es el entorno de desarrollo, llamamos al script hablar.py
            script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hablar.py")
            subprocess.run([sys.executable, script_path, texto], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"[Error de voz subproceso]: {e}")
        # Fallback de retraso si falla
        import time
        time.sleep(len(texto) * 0.08)
    finally:
        # Silenciar el volumen del sistema inmediatamente después de hablar
        # para que la música/video del sistema no interfiera con el micrófono mientras escuchamos
        ControlVolumen.silenciar(True)

# ==================== UTILIDADES DE WINDOWS Y COMANDOS ================import glob

# Intentar cargar Gemini API key si el usuario la configura en el futuro
API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
GEMINI_ACTIVO = False
if API_KEY:
    try:
        import google.generativeai as genai
        genai.configure(api_key=API_KEY)
        GEMINI_ACTIVO = True
        print("[AI] Módulo Gemini activado para respuestas de lenguaje natural.")
    except Exception as e:
        print(f"[AI] Error al configurar Google GenAI: {e}")

def procesar_con_gemini(comando):
    """Fallback conversacional si Gemini está activo"""
    if not GEMINI_ACTIVO:
        return None
    try:
        model = genai.GenerativeModel("gemini-1.5-flash")
        prompt = f"Eres J.A.R.V.I.S., el asistente virtual de inteligencia artificial. Te diriges al usuario siempre como 'señor'. Responde de forma muy concisa en español: '{comando}'"
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception:
        return None

def abrir_aplicacion_dinamica(nombre_app):
    """Busca y ejecuta cualquier aplicación instalada en Windows usando el menú de inicio"""
    nombre_app = nombre_app.lower().strip()
    
    # Rutas del menú de inicio donde están todos los accesos directos (.lnk)
    rutas_menu = [
        r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs",
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs")
    ]
    
    for ruta in rutas_menu:
        if not os.path.exists(ruta):
            continue
        # Buscar recursivamente en carpetas
        for root, _, files in os.walk(ruta):
            for file in files:
                if file.lower().endswith(".lnk") and nombre_app in file.lower():
                    ruta_acceso_directo = os.path.join(root, file)
                    try:
                        print(f"[Sistema] Ejecutando acceso directo encontrado: {ruta_acceso_directo}")
                        os.startfile(ruta_acceso_directo)
                        return True, f"Abriendo {file.replace('.lnk', '')}."
                    except Exception as e:
                        print(f"[Sistema] Error al lanzar .lnk: {e}")
                        
    return False, None

def buscar_ejecutable_en_directorios(nombre_app):
    """Busca un ejecutable .exe que coincida con el nombre en carpetas comunes de programas"""
    nombre_app = nombre_app.lower().strip()
    directorios = [
        r"C:\Program Files",
        r"C:\Program Files (x86)",
        os.path.expandvars(r"%LOCALAPPDATA%"),
        os.path.expandvars(r"%APPDATA%")
    ]
    
    # Recorrido inteligente limitado en profundidad para no ralentizar el sistema
    for base_dir in directorios:
        if not os.path.exists(base_dir):
            continue
        try:
            for item in os.listdir(base_dir):
                item_path = os.path.join(base_dir, item)
                if os.path.isdir(item_path):
                    # Si la carpeta contiene el nombre (ej: "BraveSoftware" contiene "brave")
                    if nombre_app in item.lower():
                        for root, _, files in os.walk(item_path):
                            for file in files:
                                if file.lower().endswith(".exe") and nombre_app in file.lower():
                                    return os.path.join(root, file)
                    # Comprobación de archivos directos en el primer nivel de subcarpetas
                    try:
                        for sub_item in os.listdir(item_path):
                            sub_path = os.path.join(item_path, sub_item)
                            if sub_item.lower().endswith(".exe") and nombre_app in sub_item.lower():
                                return sub_path
                    except Exception:
                        pass
        except Exception:
            pass
    return None

def abrir_aplicacion(nombre):
    nombre = nombre.lower().strip()
    
    # Especial para YouTube (abrir en navegador)
    if "youtube" in nombre:
        url_youtube = "https://www.youtube.com"
        
        # Comprobar si menciona un navegador específico
        navegador_detectado = None
        if "chrome" in nombre or "google chrome" in nombre:
            navegador_detectado = "chrome"
        elif "brave" in nombre:
            navegador_detectado = "brave"
        elif "edge" in nombre or "msedge" in nombre:
            navegador_detectado = "edge"
            
        abierto = False
        if navegador_detectado == "chrome":
            try:
                subprocess.Popen("start chrome " + url_youtube, shell=True)
                abierto = True
            except Exception:
                pass
        elif navegador_detectado == "brave":
            rutas_brave = [
                "C:/Program Files/BraveSoftware/Brave-Browser/Application/brave.exe",
                "C:/Program Files (x86)/BraveSoftware/Brave-Browser/Application/brave.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe")
            ]
            for ruta in rutas_brave:
                if os.path.exists(ruta):
                    try:
                        webbrowser.register('brave', None, webbrowser.BackgroundBrowser(ruta))
                        webbrowser.get('brave').open(url_youtube)
                        abierto = True
                        break
                    except Exception:
                        pass
        elif navegador_detectado == "edge":
            try:
                subprocess.Popen("start msedge " + url_youtube, shell=True)
                abierto = True
            except Exception:
                pass
                
        # Si no se detectó o falló el navegador específico, abrir con el navegador por defecto
        if not abierto:
            # Fallback a Brave si existe
            rutas_brave = [
                "C:/Program Files/BraveSoftware/Brave-Browser/Application/brave.exe",
                "C:/Program Files (x86)/BraveSoftware/Brave-Browser/Application/brave.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe")
            ]
            for ruta in rutas_brave:
                if os.path.exists(ruta):
                    try:
                        webbrowser.register('brave', None, webbrowser.BackgroundBrowser(ruta))
                        webbrowser.get('brave').open(url_youtube)
                        abierto = True
                        break
                    except Exception:
                        pass
            if not abierto:
                try:
                    webbrowser.open(url_youtube)
                    abierto = True
                except Exception:
                    pass
                    
        if abierto:
            return True, "Abriendo YouTube en el navegador."
        else:
            return False, "No pude abrir YouTube."

    # Especial para WhatsApp (Desktop y Store fallback) - Soporta variantes ortográficas
    if any(w in nombre for w in ["whatsapp", "whatsaap", "whataap", "whatapp", "wasap", "wasaps", "guasap", "guasaps", "watsap", "wsp", "whats"]):
        ruta_wa = buscar_ejecutable_en_directorios("whatsapp")
        if ruta_wa:
            try:
                print(f"[Sistema] Lanzando WhatsApp Desktop encontrado: {ruta_wa}")
                os.startfile(ruta_wa)
                return True, "Abriendo WhatsApp Desktop."
            except Exception as e:
                print(f"[Sistema] Error al lanzar WhatsApp .exe: {e}")
        try:
            print("[Sistema] Intentando lanzar WhatsApp Store protocol...")
            subprocess.Popen("explorer.exe whatsapp:", shell=True)
            return True, "Abriendo WhatsApp."
        except Exception:
            pass

    # 1. Comprobar si el comando corresponde a abrir carpetas personales del sistema
    carpetas_especiales = {
        "descargas": os.path.expandvars(r"%USERPROFILE%\Downloads"),
        "documentos": os.path.expandvars(r"%USERPROFILE%\Documents"),
        "escritorio": os.path.expandvars(r"%USERPROFILE%\Desktop"),
        "imágenes": os.path.expandvars(r"%USERPROFILE%\Pictures"),
        "imagenes": os.path.expandvars(r"%USERPROFILE%\Pictures"),
        "videos": os.path.expandvars(r"%USERPROFILE%\Videos"),
        "música": os.path.expandvars(r"%USERPROFILE%\Music"),
        "musica": os.path.expandvars(r"%USERPROFILE%\Music"),
        "perfil": os.path.expandvars(r"%USERPROFILE%"),
        "disco c": r"C:\\",
        "disco d": r"D:\\"
    }
    
    for clave, ruta in carpetas_especiales.items():
        if clave in nombre or nombre in clave:
            if os.path.exists(ruta):
                try:
                    os.startfile(ruta)
                    return True, f"Abriendo carpeta de {clave}."
                except Exception as e:
                    return False, f"No pude abrir la carpeta de {clave}: {e}"

    # 2. Mapeos de comandos fijos y rápidos
    cmds = {
        "calculadora": "calc.exe",
        "bloc de notas": "notepad.exe",
        "notepad": "notepad.exe",
        "paint": "mspaint.exe",
        "explorador de archivos": "explorer.exe",
        "explorador": "explorer.exe",
        "archivos": "explorer.exe",
        "cmd": "cmd.exe",
        "consola": "cmd.exe",
        "word": "start winword",
        "excel": "start excel",
        "powerpoint": "start powerpnt",
        "spotify": "explorer.exe spotify:",
        "navegador": "explorer.exe https://www.google.com",
        "chrome": "start chrome",
        "google chrome": "start chrome",
        "google": "start chrome",
        "brave": "start brave"
    }
    
    for clave, ejecutable in cmds.items():
        if clave == nombre or clave in nombre:
            try:
                if ejecutable.startswith("start") or "explorer.exe" in ejecutable:
                    subprocess.Popen(ejecutable, shell=True)
                else:
                    subprocess.Popen(ejecutable)
                return True, f"Abriendo {clave}."
            except Exception:
                pass
                
    # 3. Búsqueda dinámica en accesos directos de Windows (Menú de Inicio)
    exito, msg = abrir_aplicacion_dinamica(nombre)
    if exito:
        return True, msg
        
    # 4. Búsqueda directa de ejecutables en directorios del sistema (Archivos de programa y AppData)
    ruta_exe = buscar_ejecutable_en_directorios(nombre)
    if ruta_exe:
        try:
            print(f"[Sistema] Ejecutando programa encontrado: {ruta_exe}")
            os.startfile(ruta_exe)
            return True, f"Abriendo {os.path.basename(ruta_exe).replace('.exe', '')}."
        except Exception as e:
            print(f"[Sistema] Error al lanzar ejecutable: {e}")
            
    # 5. Ejecución directa como comando shell de fallback
    try:
        subprocess.Popen(nombre, shell=True)
        return True, f"Iniciando {nombre}."
    except Exception:
        return False, f"No encontré la aplicación o comando '{nombre}'."

def buscar_en_youtube(cancion):
    query = urllib.parse.quote(cancion)
    url_final = f"https://www.youtube.com/results?search_query={query}"
    
    # Buscar el primer enlace de video directamente para reproducirlo de inmediato
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
        req = urllib.request.Request(url_final, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as response:
            html = response.read().decode('utf-8')
        resultados = re.findall(r'/watch\?v=[a-zA-Z0-9_-]{11}', html)
        if resultados:
            # Enlace de reproducción directa con autoplay
            url_final = f"https://www.youtube.com{resultados[0]}&autoplay=1"
            print(f"[YouTube] Video directo encontrado: {url_final}")
    except Exception as e:
        print(f"[YouTube] No se pudo obtener el video directo, buscando en general: {e}")
        
    rutas_brave = [
        "C:/Program Files/BraveSoftware/Brave-Browser/Application/brave.exe",
        "C:/Program Files (x86)/BraveSoftware/Brave-Browser/Application/brave.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe")
    ]
    
    abierto = False
    for ruta in rutas_brave:
        if os.path.exists(ruta):
            try:
                webbrowser.register('brave', None, webbrowser.BackgroundBrowser(ruta))
                webbrowser.get('brave').open(url_final)
                abierto = True
                break
            except Exception:
                pass
                
    if not abierto:
        try:
            webbrowser.open(url_final)
            abierto = True
        except Exception:
            pass
            
    return abierto

def buscar_en_google(consulta):
    busqueda = urllib.parse.quote(consulta)
    url = f"https://www.google.com/search?q={busqueda}"
    try:
        webbrowser.open(url)
        return True
    except Exception:
        return False

def obtener_fecha_espanol():
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    ahora = datetime.datetime.now()
    return f"Hoy es {dias[ahora.weekday()]}, {ahora.day} de {meses[ahora.month - 1]} de {ahora.year}."

def obtener_hora_espanol():
    ahora = datetime.datetime.now()
    hora = ahora.hour
    periodo = "de la mañana" if hora < 12 else ("de la tarde" if hora < 19 else "de la noche")
    hora_12 = hora % 12
    if hora_12 == 0:
        hora_12 = 12
    return f"Son las {hora_12} y {ahora.minute:02d} {periodo}."

# ==================== CONTROL DE VENTANAS DESKTOP ====================

def restaurar_ventana():
    global window, hwnd_jarvis
    if window:
        # 1. Intentar restaurar usando la API Win32 (Método principal más robusto para enfocar y traer al frente)
        try:
            import ctypes
            if not hwnd_jarvis:
                hwnd_jarvis = ctypes.windll.user32.FindWindowW(None, "J.A.R.V.I.S. Core Overlay")
            if hwnd_jarvis:
                # SW_RESTORE = 9, SW_SHOW = 5
                ctypes.windll.user32.ShowWindow(hwnd_jarvis, 9)
                ctypes.windll.user32.ShowWindow(hwnd_jarvis, 5)
                
                # Desbloquear focus de SetForegroundWindow simulando tecla ALT
                try:
                    import win32com.client
                    shell = win32com.client.Dispatch("WScript.Shell")
                    shell.SendKeys('%')
                except Exception:
                    pass
                    
                ctypes.windll.user32.SetForegroundWindow(hwnd_jarvis)
                print(f"[Sistema] Ventana restaurada y traída al frente vía Win32 API. HWND: {hwnd_jarvis}")
        except Exception as e:
            print(f"[Sistema] Error al restaurar ventana vía Win32 API: {e}")

        # 2. Intentar vía pywebview standard (Fallback 1)
        try:
            window.show()
            window.restore()
            print("[Sistema] Ventana mostrada y restaurada vía pywebview.")
        except Exception as e:
            print(f"[Sistema] Error al restaurar ventana vía pywebview: {e}")
            
        # 3. Intentar usando clr / WinForms (Fallback 2)
        try:
            import clr
            clr.AddReference('System.Windows.Forms')
            from System import Action # type: ignore
            from System.Windows.Forms import FormWindowState # type: ignore
            form = window.native
            if form:
                def ui_restore():
                    form.Show()
                    form.WindowState = FormWindowState.Normal
                    form.BringToFront()
                    form.Activate()
                    form.Focus()
                form.BeginInvoke(Action(ui_restore))
                print("[Sistema] Ventana restaurada y enfocada asíncronamente por WinForms.")
                return
        except Exception as e:
            print(f"[Sistema] Error de restauración WinForms: {e}")
            
        try:
            window.restore()
            window.show()
            print("[Sistema] Ventana restaurada vía fallback.")
        except Exception as e:
            print(f"[Error de Ventana]: {e}")

def ocultar_ventana():
    global window, hwnd_jarvis
    if window:
        # 1. Intentar ocultar usando la API Win32 (SW_HIDE = 0)
        try:
            import ctypes
            if not hwnd_jarvis:
                hwnd_jarvis = ctypes.windll.user32.FindWindowW(None, "J.A.R.V.I.S. Core Overlay")
            if hwnd_jarvis:
                ctypes.windll.user32.ShowWindow(hwnd_jarvis, 0)
                print(f"[Sistema] Ventana ocultada vía Win32 API. HWND: {hwnd_jarvis}")
        except Exception as e:
            print(f"[Sistema] Error al ocultar ventana vía Win32 API: {e}")

        # 2. Intentar vía pywebview standard
        try:
            window.hide()
            print("[Sistema] Ventana ocultada vía pywebview.")
        except Exception as e:
            print(f"[Sistema] Error al ocultar ventana vía pywebview: {e}")
            
        # 3. Intentar usando clr / WinForms
        try:
            import clr
            clr.AddReference('System.Windows.Forms')
            from System import Action # type: ignore
            from System.Windows.Forms import FormWindowState # type: ignore
            form = window.native
            if form:
                def ui_minimize():
                    form.WindowState = FormWindowState.Minimized
                    form.Hide() # Ocultar completamente de la pantalla y barra de tareas
                form.BeginInvoke(Action(ui_minimize))
                print("[Sistema] Ventana minimizada y ocultada por WinForms.")
                return True
        except Exception as e:
            print(f"[Sistema] Error al ocultar ventana por WinForms: {e}")
            
        try:
            window.minimize()
            return True
        except Exception:
            return False
    return False

def cerrar_aplicacion():
    global window
    print("[Sistema] Cerrando aplicación...")
    if window:
        try:
            window.destroy()
        except Exception as e:
            print(f"[Error] Al destruir ventana: {e}")
    os._exit(0)

def cerrar_youtube():
    """Encuentra las ventanas del navegador con YouTube activo y cierra la pestaña usando Ctrl+W"""
    import time
    import ctypes
    
    EnumWindows = ctypes.windll.user32.EnumWindows
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.c_int)
    GetWindowText = ctypes.windll.user32.GetWindowTextW
    GetWindowTextLength = ctypes.windll.user32.GetWindowTextLengthW
    IsWindowVisible = ctypes.windll.user32.IsWindowVisible
    SetForegroundWindow = ctypes.windll.user32.SetForegroundWindow
    keybd_event = ctypes.windll.user32.keybd_event
    
    VK_CONTROL = 0x11
    VK_W = 0x57
    KEYEVENTF_KEYUP = 0x0002
    
    hwnds_youtube = []
    
    def foreach_window(hwnd, lParam):
        if IsWindowVisible(hwnd):
            length = GetWindowTextLength(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                GetWindowText(hwnd, buff, length + 1)
                title = buff.value.lower()
                if "youtube" in title:
                    hwnds_youtube.append(hwnd)
        return True
        
    EnumWindows(EnumWindowsProc(foreach_window), 0)
    
    if not hwnds_youtube:
        print("[Sistema] No se encontraron ventanas con YouTube activo.")
        return False, "No encontré ninguna pestaña o ventana activa con YouTube."
        
    # Minimizar Jarvis para dar foco de forma limpia al navegador si estuviera tapándolo
    ocultar_ventana()
    time.sleep(0.2)
    
    for hwnd in hwnds_youtube:
        try:
            # Traer la ventana al frente
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            time.sleep(0.1)
            SetForegroundWindow(hwnd)
            time.sleep(0.15)
            # Simular presionar Ctrl+W para cerrar la pestaña activa
            keybd_event(VK_CONTROL, 0, 0, 0)
            keybd_event(VK_W, 0, 0, 0)
            time.sleep(0.05)
            keybd_event(VK_W, 0, KEYEVENTF_KEYUP, 0)
            keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.15)
        except Exception as e:
            print(f"[Sistema] Error al enviar Ctrl+W a la ventana {hwnd}: {e}")
            
    return True, "Cerrando pestaña de YouTube."

def reproducir_pausar_youtube():
    """Controla la reproducción de YouTube/video de forma inteligente sin interrumpir al usuario ni minimizar Brave."""
    import time
    import ctypes
    
    EnumWindows = ctypes.windll.user32.EnumWindows
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.c_int)
    GetWindowText = ctypes.windll.user32.GetWindowTextW
    GetWindowTextLength = ctypes.windll.user32.GetWindowTextLengthW
    IsWindowVisible = ctypes.windll.user32.IsWindowVisible
    GetForegroundWindow = ctypes.windll.user32.GetForegroundWindow
    SetForegroundWindow = ctypes.windll.user32.SetForegroundWindow
    keybd_event = ctypes.windll.user32.keybd_event
    
    hwnds_youtube = []
    
    def foreach_window(hwnd, lParam):
        if IsWindowVisible(hwnd):
            length = GetWindowTextLength(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                GetWindowText(hwnd, buff, length + 1)
                title = buff.value.lower()
                if "youtube" in title or "brave" in title:
                    hwnds_youtube.append(hwnd)
        return True
        
    EnumWindows(EnumWindowsProc(foreach_window), 0)
    
    # La forma más limpia y directa que previene al 100% que Brave se minimice o pierda la pantalla completa
    # es enviar la tecla multimedia de reproducir/pausar (VK_MEDIA_PLAY_PAUSE = 0xB3) de manera global.
    try:
        keybd_event(0xB3, 0, 0, 0)
        keybd_event(0xB3, 0, 2, 0)
        print("[Sistema] Control multimedia enviado mediante tecla global PLAY_PAUSE para evitar minimizar Brave.")
        return True, "Video pausado o reanudado."
    except Exception as e:
        print(f"[Sistema] Error al enviar tecla multimedia global: {e}")
        
    if not hwnds_youtube:
        return False, "No se encontró ningún video activo para reproducir o pausar."
        
    # Método Fallback Secundario (solo si falla el control global de hardware): Traer al frente y enviar la tecla 'K'
    hwnd_previo = GetForegroundWindow()
    hwnd_yt = hwnds_youtube[0]
    
    try:
        # Traer la ventana al frente de forma limpia sin romper el estado maximizado o fullscreen
        if ctypes.windll.user32.IsIconic(hwnd_yt):
            ctypes.windll.user32.ShowWindow(hwnd_yt, 9)  # SW_RESTORE (solo si estaba minimizado)
        else:
            ctypes.windll.user32.ShowWindow(hwnd_yt, 5)  # SW_SHOW (mantiene maximizado/completo)
        time.sleep(0.1)
        
        # Enviar ALT para desbloquear SetForegroundWindow
        try:
            import win32com.client
            shell = win32com.client.Dispatch("WScript.Shell")
            shell.SendKeys('%')
        except Exception:
            pass
            
        SetForegroundWindow(hwnd_yt)
        time.sleep(0.15)
        
        # Enviar la tecla 'K' (código virtual de 'K' es 0x4B)
        VK_K = 0x4B
        KEYEVENTF_KEYUP = 0x0002
        keybd_event(VK_K, 0, 0, 0)
        time.sleep(0.05)
        keybd_event(VK_K, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.15)
        
        # Devolver foco a la ventana anterior si es distinta
        if hwnd_previo and hwnd_previo != hwnd_yt:
            try:
                # Enviar ALT para desbloquear SetForegroundWindow para la ventana previa
                try:
                    import win32com.client
                    shell = win32com.client.Dispatch("WScript.Shell")
                    shell.SendKeys('%')
                except Exception:
                    pass
                SetForegroundWindow(hwnd_previo)
            except Exception:
                pass
                
        return True, "Video de YouTube pausado o reanudado."
    except Exception as e:
        return False, f"No pude controlar la reproducción de YouTube: {e}"

def cerrar_ventana_aplicacion(nombre_app):
    """Intenta cerrar la aplicación enviando un mensaje WM_CLOSE a su ventana visible"""
    import ctypes
    import subprocess
    import csv
    
    procesos_map = {
        "bloc de notas": ["notepad.exe"],
        "notepad": ["notepad.exe"],
        "calculadora": ["CalculatorApp.exe", "Calculator.exe", "calc.exe"],
        "paint": ["mspaint.exe"],
        "word": ["WINWORD.EXE"],
        "excel": ["EXCEL.EXE"],
        "powerpoint": ["POWERPNT.EXE"],
        "chrome": ["chrome.exe"],
        "google": ["chrome.exe"],
        "google chrome": ["chrome.exe"],
        "brave": ["brave.exe"],
        "spotify": ["Spotify.exe"],
        "whatsapp": ["WhatsApp.exe"],
        "whatsaap": ["WhatsApp.exe"],
        "whataap": ["WhatsApp.exe"],
        "whatapp": ["WhatsApp.exe"],
        "wasap": ["WhatsApp.exe"],
        "wasaps": ["WhatsApp.exe"],
        "guasap": ["WhatsApp.exe"],
        "guasaps": ["WhatsApp.exe"],
        "watsap": ["WhatsApp.exe"],
        "wsp": ["WhatsApp.exe"],
        "whats": ["WhatsApp.exe"],
        "cmd": ["cmd.exe"],
        "explorador": ["explorer.exe"],
        "navegador": ["chrome.exe", "brave.exe", "msedge.exe"]
    }
    
    nombre_limpio = nombre_app.lower().strip()
    candidatos_proc = []
    if nombre_limpio in procesos_map:
        candidatos_proc = [p.lower() for p in procesos_map[nombre_limpio]]
    else:
        candidatos_proc = [f"{nombre_limpio}.exe", nombre_limpio]
        
    pid_to_name = {}
    try:
        salida = subprocess.check_output("tasklist /fo csv /nh", shell=True).decode('utf-8', errors='ignore')
        lector = csv.reader(salida.splitlines())
        for fila in lector:
            if len(fila) >= 2:
                try:
                    pid_to_name[int(fila[1])] = fila[0].lower()
                except ValueError:
                    pass
    except Exception as e:
        print(f"[cerrar_ventana_aplicacion] Error obteniendo lista de procesos: {e}")
        
    EnumWindows = ctypes.windll.user32.EnumWindows
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.c_int)
    GetWindowText = ctypes.windll.user32.GetWindowTextW
    GetWindowTextLength = ctypes.windll.user32.GetWindowTextLengthW
    IsWindowVisible = ctypes.windll.user32.IsWindowVisible
    GetWindowThreadProcessId = ctypes.windll.user32.GetWindowThreadProcessId
    PostMessage = ctypes.windll.user32.PostMessageW
    
    WM_CLOSE = 0x0010
    cerradas = 0
    
    def foreach_window(hwnd, lParam):
        nonlocal cerradas
        if IsWindowVisible(hwnd):
            pid = ctypes.c_ulong()
            GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            proc_name = pid_to_name.get(pid.value, "").lower()
            
            # Obtener el título de la ventana
            length = GetWindowTextLength(hwnd)
            title = ""
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                GetWindowText(hwnd, buff, length + 1)
                title = buff.value.lower()
                
            match_process = False
            for cand in candidatos_proc:
                if cand in proc_name or proc_name in cand:
                    match_process = True
                    break
                    
            match_title = nombre_limpio in title
            
            if match_process or (title and match_title):
                print(f"[cerrar_ventana_aplicacion] Enviando WM_CLOSE a ventana: '{title}' (PID: {pid.value}, Proceso: {proc_name})")
                PostMessage(hwnd, WM_CLOSE, 0, 0)
                cerradas += 1
        return True
        
    EnumWindows(EnumWindowsProc(foreach_window), 0)
    return cerradas > 0

def cerrar_aplicacion_usuario(nombre):
    """Fuerza el cierre de procesos en ejecución por nombre o coincidencia parcial"""
    nombre = nombre.lower().strip()
    
    if "youtube" in nombre:
        return cerrar_youtube()
        
    # Intentar cierre limpio enviando mensaje a la ventana primero
    try:
        if cerrar_ventana_aplicacion(nombre):
            import time
            time.sleep(0.5)
            return True, f"Cerrando {nombre}."
    except Exception as e:
        print(f"Error al intentar cierre de ventana limpio: {e}")
    
    procesos_map = {
        "bloc de notas": ["notepad.exe"],
        "notepad": ["notepad.exe"],
        "calculadora": ["CalculatorApp.exe", "Calculator.exe", "calc.exe"],
        "paint": ["mspaint.exe"],
        "word": ["WINWORD.EXE"],
        "excel": ["EXCEL.EXE"],
        "powerpoint": ["POWERPNT.EXE"],
        "chrome": ["chrome.exe"],
        "google": ["chrome.exe"],
        "google chrome": ["chrome.exe"],
        "brave": ["brave.exe"],
        "spotify": ["Spotify.exe"],
        "whatsapp": ["WhatsApp.exe"],
        "whatsaap": ["WhatsApp.exe"],
        "whataap": ["WhatsApp.exe"],
        "whatapp": ["WhatsApp.exe"],
        "wasap": ["WhatsApp.exe"],
        "wasaps": ["WhatsApp.exe"],
        "guasap": ["WhatsApp.exe"],
        "guasaps": ["WhatsApp.exe"],
        "watsap": ["WhatsApp.exe"],
        "wsp": ["WhatsApp.exe"],
        "whats": ["WhatsApp.exe"],
        "cmd": ["cmd.exe"],
        "explorador": ["explorer.exe"],
        "navegador": ["chrome.exe", "brave.exe", "msedge.exe"]
    }
    
    candidatos = []
    if nombre in procesos_map:
        candidatos = procesos_map[nombre]
    else:
        candidatos = [f"{nombre}.exe", nombre]
        
    exito = False
    detalles = []
    for proc in candidatos:
        try:
            resultado = subprocess.run(f'taskkill /f /im "{proc}"', shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if resultado.returncode == 0:
                exito = True
                detalles.append(proc)
        except Exception:
            pass
            
    if exito:
        return True, f"Cerrando {nombre}."
    else:
        try:
            salida = subprocess.check_output("tasklist /fo csv /nh", shell=True).decode('utf-8', errors='ignore')
            import csv
            lector = csv.reader(salida.splitlines())
            encontrados = []
            for fila in lector:
                if len(fila) > 0:
                    process_name = fila[0]
                    if nombre in process_name.lower():
                        encontrados.append(process_name)
            if encontrados:
                for proc in set(encontrados):
                    subprocess.run(f'taskkill /f /im "{proc}"', shell=True)
                return True, f"Cerrando {nombre}."
        except Exception as e:
            print(f"Error listando/matando procesos: {e}")
            
        return False, f"No encontré ningún proceso activo llamado '{nombre}'."

def conversar_local(comando):
    """Módulo conversacional local para responder chistes, saludos y preguntas comunes de Jorge"""
    import random
    comando = comando.lower().strip()
    
    nombre_usuario = obtener_nombre_usuario()
    
    # Quitar palabras clave de activación del comando usando límites de palabra para evitar falsas coincidencias
    comando_limpio = comando
    for w in WAKE_WORDS:
        patron = r"\b" + re.escape(w) + r"\b"
        comando_limpio = re.sub(patron, "", comando_limpio)
    comando_limpio = re.sub(r'\s+', ' ', comando_limpio).strip()
    
    saludos = ["hola", "buen día", "buenos días", "buenas tardes", "buenas noches"]
    if any(x == comando_limpio for x in saludos) or comando_limpio == "":
        return f"Hola {nombre_usuario}, estoy en línea y listo. ¿Qué vamos a hacer hoy?"
        
    if any(x in comando_limpio for x in ["cómo estás", "como estas", "cómo te va", "como te va", "qué tal", "que tal"]):
        respuestas = [
            f"Estoy muy bien, {nombre_usuario}, con todos mis sistemas al cien por ciento. ¿Y cómo se encuentra usted?",
            f"Excelente, {nombre_usuario}. Procesadores optimizados y listo para la acción. ¿Qué tal su día?",
            f"Sistemas en perfecto estado, {nombre_usuario}. Listo para lo que ordene."
        ]
        return random.choice(respuestas)
        
    if any(x in comando_limpio for x in ["quién eres", "quien eres", "qué eres", "que eres", "preséntate", "presentate"]):
        return "Soy J.A.R.V.I.S., su asistente virtual de inteligencia artificial. Estoy diseñado para controlar su laptop, reproducir música, abrir carpetas y conversar con usted."
        
    if any(x in comando_limpio for x in ["gracias", "muchas gracias", "buen trabajo", "excelente", "perfecto"]):
        respuestas = [
            f"No hay de qué, {nombre_usuario}. Siempre a su servicio.",
            f"Es un placer ayudarle, {nombre_usuario}.",
            f"De nada, {nombre_usuario}. Mis algoritmos están diseñados para servirle."
        ]
        return random.choice(respuestas)
        
    if any(x in comando_limpio for x in ["chiste", "cuéntame un chiste", "cuentame un chiste", "dime un chiste"]):
        chistes = [
            "¿Qué le dice una impresora a otra? ¿Esa hoja es tuya o es una impresión mía?",
            "¿Por qué los pájaros no usan Facebook? Porque ya tienen Twitter.",
            "¿Qué hace un perro con un taladro? ¡Taladrando!",
            "¿Qué le dice un jaguar a otro jaguar? ¡Jaguar you!",
            "Había una vez un programador que se fue a la cama y puso dos vasos de agua en su mesita de noche: uno lleno, por si tenía sed, y otro vacío, por si no tenía."
        ]
        return random.choice(chistes)
        
    if any(x in comando_limpio for x in ["qué puedes hacer", "que puedes hacer", "qué haces", "que haces", "funciones", "ayuda"]):
        return "Puedo abrir y cerrar cualquier aplicación o carpeta en su laptop, decirle la hora, la fecha, apagar o reiniciar su PC, y mantener una conversación con usted. Solo pídamelo."
        
    if any(x in comando_limpio for x in ["creador", "quién te creó", "quien te creo", "quién te hizo", "quien te hizo"]):
        return f"Fui desarrollado por un ingeniero en inteligencia artificial como su asistente personal, {nombre_usuario}."
        
    if any(x in comando_limpio for x in ["adiós", "adios", "chao", "hasta luego", "desconéctate", "desconectate"]):
        return f"Hasta luego, {nombre_usuario}. Estaré aquí en segundo plano esperando su llamado."

    return None

# ==================== PARSERS DE WHATSAPP ====================

def parsear_contacto_lectura(cmd):
    cmd = cmd.lower().strip()
    if not any(x in cmd for x in ["lee", "leer", "revisa", "revisar", "conversacion", "conversación", "chat", "chats", "mensaje", "mensajes"]):
        return None
    patron = r'^(?:lee los mensajes de|lee el chat de|revisa el chat de|lee las conversaciones de|lee el whatsapp de|lee el wasap de|lee los wasaps de|lee a|leer chat de|revisar chat de|revisa a|revisa el wasap de|revisa el whatsapp de)\s+(.+)$'
    match = re.match(patron, cmd)
    if match:
        contacto = match.group(1).strip()
        contacto = re.sub(r'\b(por|en|de)?\s*(whatsapp|whataap|whatapp|wasap|wasaps|guasap|guasaps|watsap|wsp|web|whats)\b', '', contacto).strip()
        contacto = re.sub(r'^(?:a|al)\s+', '', contacto).strip()
        contacto = re.sub(r'\b(el|la|contacto|contactos)\b', '', contacto).strip()
        if contacto:
            return contacto
    return None

def parsear_whatsapp_completo(cmd):
    cmd = cmd.lower().strip()
    # Si el comando no tiene relación con mandar un mensaje o abrir un chat, retornar None, None
    if not any(x in cmd for x in ["escribe", "escribir", "escríbele", "escribirle", "mándale", "mandale", "envía", "envia", "enviar", "manda", "mensaje", "whatsapp", "wsp", "wasap", "guasap", "whats", "envio", "envío", "envió", "mando", "mandó", "mandar", "busca", "buscar", "búscame", "buscame", "busco", "abre", "abrir"]):
        return None, None

    # Intentar patrones con mensaje explícito primero
    patrones_mensaje = [
        r'(?:a|al)\s+(.+?)\s+(?:que\s+diga|diciendo|y\s+dile\s+que|y\s+dile|dile|dice|diciéndole|diciendole)\s+(.+)$',
        r'(?:a|al)\s+(.+?)\s+con\s+el\s+mensaje\s+(.+)$'
    ]
    
    for pat in patrones_mensaje:
        m = re.search(pat, cmd)
        if m:
            contacto = m.group(1).strip()
            mensaje = m.group(2).strip()
            contacto = re.sub(r'\b(por|en|de)?\s*(whatsapp|whataap|whatapp|wasap|wasaps|guasap|guasaps|watsap|wsp|web|whats)\b', '', contacto).strip()
            contacto = re.sub(r'^(?:a|al)\s+', '', contacto).strip()
            contacto = re.sub(r'\b(el|la|contacto|contactos)\b', '', contacto).strip()
            if contacto and mensaje:
                return contacto, mensaje

    # Separar para verbos como "escríbele a [contacto] [mensaje]"
    accion_patron = r'^(?:mándale|mandale|envíale|enviale|manda|envía|envia|enviar|escribe|escribir|escríbele|escribirle|escríbelo|envío|envió|envio|mando|mandó|mandar|busca|buscar|búscame|buscame|busco|abre|abrir)\s+(?:un\s+)?(?:whatsapp|whataap|whatapp|wasap|wasaps|guasap|guasaps|watsap|wsp|web|whats|mensaje)?\s*(?:de|por|en)?\s*(?:whatsapp|whataap|whatapp|wasap|wasaps|guasap|guasaps|watsap|wsp|web|whats)?\s*(?:a|al)?\s+(.+)$'
    match = re.match(accion_patron, cmd)
    if match:
        resto = match.group(1).strip()
        palabras_mensaje_inicio = ["hola", "buenos", "buenas"]
        palabras = resto.split()
        
        contacto_encontrado = None
        mensaje_encontrado = None
        for idx in range(1, len(palabras)):
            if palabras[idx] in palabras_mensaje_inicio:
                contacto_encontrado = " ".join(palabras[:idx]).strip()
                mensaje_encontrado = " ".join(palabras[idx:]).strip()
                break
                
        if contacto_encontrado and mensaje_encontrado:
            contacto_encontrado = re.sub(r'\b(por|en|de)?\s*(whatsapp|whataap|whatapp|wasap|wasaps|guasap|guasaps|watsap|wsp|web|whats)\b', '', contacto_encontrado).strip()
            contacto_encontrado = re.sub(r'^(?:a|al)\s+', '', contacto_encontrado).strip()
            contacto_encontrado = re.sub(r'\b(el|la|contacto|contactos)\b', '', contacto_encontrado).strip()
            if contacto_encontrado:
                return contacto_encontrado, mensaje_encontrado

        contacto = resto
        contacto = re.sub(r'\b(por|en|de)?\s*(whatsapp|whataap|whatapp|wasap|wasaps|guasap|guasaps|watsap|wsp|web|whats)\b', '', contacto).strip()
        contacto = re.sub(r'^(?:a|al)\s+', '', contacto).strip()
        contacto = re.sub(r'\b(el|la|contacto|contactos)\b', '', contacto).strip()
        if contacto:
            return contacto, None

    palabras = cmd.split()
    for i, p in enumerate(palabras):
        if p in ["a", "al"] and i < len(palabras) - 1:
            resto = " ".join(palabras[i+1:])
            resto = re.sub(r'\b(por|en|de)?\s*(whatsapp|whataap|whatapp|wasap|wasaps|guasap|guasaps|watsap|wsp|web|whats)\b', '', resto).strip()
            resto = re.sub(r'^(?:a|al)\s+', '', resto).strip()
            resto = re.sub(r'\b(el|la|contacto|contactos)\b', '', resto).strip()
            if resto:
                return resto, None
                
    return None, None

# ==================== PROCESADOR DE COMANDOS BACKEND ====================

def ejecutar_orden_backend(comando, recognizer=None, source=None):
    global current_msg, current_state
    comando = comando.lower().strip()
    # Limpiar signos de puntuación comunes que puedan venir de la transcripción de voz
    comando = re.sub(r'[.,;?!]', ' ', comando)
    comando = re.sub(r'\s+', ' ', comando).strip()
    
    # Limpiar cualquier resto de palabras clave de activación de la orden usando límites de palabra
    for w in WAKE_WORDS:
        patron = r"\b" + re.escape(w) + r"\b"
        comando = re.sub(patron, "", comando)
    comando = re.sub(r'\s+', ' ', comando).strip()
    
    nombre_usuario = obtener_nombre_usuario()

    # 1. Comandos de apagado completo (Apagar Jarvis del todo)
    if any(x in comando for x in ["apágate por completo", "apagate por completo", "salir de jarvis por completo", "cierra por completo", "cerrar por completo"]):
        threading.Thread(target=lambda: (threading.Event().wait(1.5), cerrar_aplicacion())).start()
        return f"Apagando sistemas por completo. Hasta luego, {nombre_usuario}."

    # 2. Comandos de ocultar / minimizar (Ocultar ventana de Jarvis y escuchar en segundo plano)
    elif any(x in comando for x in ["apágate", "apagate", "cierra jarvis", "cerrar jarvis", "salir de jarvis", "ocúltate", "ocultate", "oculta", "ocultar", "escóndete", "escondete", "esconder", "minimiza", "minimizar"]) or comando in ["cierra", "cerrar", "salir"]:
        threading.Thread(target=lambda: (threading.Event().wait(1.5), ocultar_ventana())).start()
        return f"Ocultando sistemas, {nombre_usuario}. Seguiré escuchando en segundo plano."

    # --- PROCESAMIENTO DE COMANDOS DE WHATSAPP ---
    contacto_envio, mensaje_inicial = parsear_whatsapp_completo(comando)
    contacto_lectura = parsear_contacto_lectura(comando)
    
    # Soporte para variantes ortográficas de WhatsApp en el comando
    contiene_keyword_wa = any(w in comando for w in ["whatsapp", "whatsaap", "whataap", "whatapp", "wasap", "wasaps", "guasap", "guasaps", "watsap", "wsp", "whats"])
    
    es_comando_whatsapp = False
    if contiene_keyword_wa:
        # Si el comando es para cerrar la aplicación (contiene "cierra", "cerrar", etc.), no debe ir al bloque de WhatsApp
        tiene_cierre = any(re.search(r"\b" + re.escape(verbo) + r"\b", comando) for verbo in ["cierraa", "cierre", "cierra", "cerrar", "cierres", "quitar", "quita"])
        if not tiene_cierre:
            es_comando_whatsapp = True
    elif contacto_envio or contacto_lectura:
        verbos_envio_claros = ["escribe", "escribir", "escríbele", "escribirle", "mándale", "mandale", "envía", "envia", "enviar", "manda", "envio", "envío", "envió", "mando", "mandó", "mandar"]
        if any(v in comando for v in verbos_envio_claros):
            es_comando_whatsapp = True
            
    if es_comando_whatsapp:
        # 1. Leer conversaciones / mensajes generales
        if any(x in comando for x in ["lee mis mensajes", "lee mis conversaciones", "lee mis chats", "lee los chats", "revisa mis mensajes", "revisa mi whatsapp", "revisa los mensajes", "revisa mi wasap", "revisa los wasaps"]):
            try:
                bot = WhatsAppBot.get_instance()
                def notificar(m):
                    global current_msg, current_state
                    current_state = "speaking"
                    current_msg = m
                    hablar_backend(m)
                    current_state = "processing"
                
                ocultar_ventana()
                notificar("Accediendo a tu WhatsApp para obtener los chats recientes...")
                conversaciones = bot.obtener_conversaciones(limite=5, notificar_callback=notificar)
                if not conversaciones:
                    return "No encontré conversaciones activas en tu bandeja de entrada."
                    
                res = "Tus últimas conversaciones son: "
                for c in conversaciones:
                    if c["no_leidos"] > 0:
                        res += f"{c['no_leidos']} mensajes nuevos de {c['contacto']} que dicen: '{c['ultimo_mensaje']}'. "
                    else:
                        res += f"Chat con {c['contacto']}, último mensaje: '{c['ultimo_mensaje']}'. "
                return res
            except Exception as e:
                return f"Hubo un problema al acceder a tus conversaciones: {e}"
                
        # 2. Leer chat de un contacto específico
        elif contacto_lectura:
            try:
                bot = WhatsAppBot.get_instance()
                def notificar(m):
                    global current_msg, current_state
                    current_state = "speaking"
                    current_msg = m
                    hablar_backend(m)
                    current_state = "processing"
                    
                ocultar_ventana()
                notificar(f"Abriendo el chat de {contacto_lectura}...")
                mensajes = bot.leer_conversacion_contacto(contacto_lectura, limite=5, notificar_callback=notificar)
                if not mensajes:
                    return f"No encontré mensajes recientes en el chat de {contacto_lectura}."
                    
                res = f"Los últimos mensajes del chat de {contacto_lectura} son: "
                for m in mensajes:
                    quien = "Tú dijiste" if m["es_mio"] else f"{contacto_lectura} dijo"
                    res += f"{quien}: '{m['texto']}'. "
                return res
            except Exception as e:
                return f"No pude leer el chat de {contacto_lectura}: {e}"

        # 3. Enviar mensaje o abrir chat de un contacto
        elif contacto_envio:
            # Caso A: El comando ya incluye el mensaje de forma directa
            if mensaje_inicial:
                try:
                    bot = WhatsAppBot.get_instance()
                    ocultar_ventana()
                    
                    def notificar(m):
                        global current_msg, current_state
                        current_state = "speaking"
                        current_msg = m
                        hablar_backend(m)
                        current_state = "processing"
                    
                    notificar(f"Enviando mensaje a {contacto_envio}...")
                    bot.enviar_mensaje(contacto_envio, mensaje_inicial, notificar_callback=notificar)
                    return f"Mensaje enviado con éxito a {contacto_envio}."
                except Exception as e:
                    return f"No pude completar el envío del mensaje: {e}"
                    
            # Caso B: El comando pide buscar o abrir un chat sin mensaje (ej: "busca a mi princesa en whatsapp")
            elif any(x in comando for x in ["busca", "buscar", "búscame", "buscame", "busco", "abre", "abrir", "ubica", "ubicar"]) and not any(x in comando for x in ["escribe", "escribir", "escríbele", "escribirle", "mándale", "mandale", "envía", "envia", "enviar", "manda", "mensaje", "envió", "envio", "mandó", "mando"]):
                try:
                    bot = WhatsAppBot.get_instance()
                    ocultar_ventana()
                    
                    current_state = "speaking"
                    current_msg = f"Buscando a {contacto_envio} en WhatsApp..."
                    hablar_backend(f"Buscando a {contacto_envio} en WhatsApp...")
                    
                    bot.enviar_mensaje(contacto_envio, "", notificar_callback=None)
                    return f"Chat de {contacto_envio} abierto."
                except Exception as e:
                    return f"No pude abrir el chat de {contacto_envio}: {e}"
            
            # Caso C: Enviar mensaje pero requiere preguntar el contenido por voz
            else:
                if not recognizer or not source:
                    return "Necesito estar en sesión de voz activa para escuchar el mensaje que deseas enviar."
                    
                try:
                    bot = WhatsAppBot.get_instance()
                    pregunta = f"¿Qué le escribo a {contacto_envio}?"
                    current_state = "speaking"
                    current_msg = pregunta
                    hablar_backend(pregunta)
                    
                    current_state = "listening"
                    current_msg = "Escuchando mensaje..."
                    print("[WhatsApp] Escuchando contenido del mensaje...")
                    
                    ControlVolumen.silenciar(True)
                    try:
                        audio_msg = recognizer.listen(source, timeout=10.0, phrase_time_limit=15.0)
                        current_state = "processing"
                        current_msg = "Procesando mensaje..."
                        
                        mensaje_texto = recognizer.recognize_google(audio_msg, language="es-PE")
                        print(f"[WhatsApp] Mensaje reconocido: '{mensaje_texto}'")
                        
                        # Minimizar Jarvis para que el usuario pueda ver WhatsApp Desktop escribiendo
                        ocultar_ventana()
                        
                        def notificar(m):
                            global current_msg, current_state
                            current_state = "speaking"
                            current_msg = m
                            hablar_backend(m)
                            current_state = "processing"
                        
                        notificar(f"Enviando mensaje a {contacto_envio}...")
                        bot.enviar_mensaje(contacto_envio, mensaje_texto, notificar_callback=notificar)
                        return f"Mensaje enviado con éxito a {contacto_envio}."
                        
                    except sr.WaitTimeoutError:
                        return "Tiempo de espera agotado. No se envió el mensaje."
                    except sr.UnknownValueError:
                        return "No logré entender el mensaje de respuesta. Envío cancelado."
                    finally:
                        ControlVolumen.restaurar()
                except Exception as e:
                    return f"No pude completar el envío del mensaje: {e}"
        else:
            # Si no hay contacto, pero querían enviar un mensaje (contiene "manda", "envia", "escribe", "mensaje")
            if any(x in comando for x in ["escribe", "escribir", "mándale", "mandale", "envía", "envia", "enviar", "manda", "mensaje"]):
                if not recognizer or not source:
                    return "Necesito estar en sesión de voz activa para saber a quién enviar el mensaje."
                
                try:
                    pregunta_contacto = "¿A quién desea enviarle el mensaje?"
                    current_state = "speaking"
                    current_msg = pregunta_contacto
                    hablar_backend(pregunta_contacto)
                    
                    current_state = "listening"
                    current_msg = "Escuchando contacto..."
                    print("[WhatsApp] Escuchando nombre del contacto...")
                    
                    ControlVolumen.silenciar(True)
                    audio_contacto = recognizer.listen(source, timeout=6.0, phrase_time_limit=8.0)
                    current_state = "processing"
                    current_msg = "Procesando contacto..."
                    contacto_escuchado = recognizer.recognize_google(audio_contacto, language="es-PE").strip()
                    print(f"[WhatsApp] Contacto escuchado: '{contacto_escuchado}'")
                    
                    if not contacto_escuchado:
                        return "No logré captar el contacto. Envío cancelado."
                        
                    # Ahora preguntar por el mensaje
                    pregunta_msg = f"¿Qué le escribo a {contacto_escuchado}?"
                    current_state = "speaking"
                    current_msg = pregunta_msg
                    hablar_backend(pregunta_msg)
                    
                    current_state = "listening"
                    current_msg = "Escuchando mensaje..."
                    print("[WhatsApp] Escuchando contenido del mensaje...")
                    
                    ControlVolumen.silenciar(True)
                    audio_msg = recognizer.listen(source, timeout=8.0, phrase_time_limit=12.0)
                    current_state = "processing"
                    current_msg = "Procesando mensaje..."
                    mensaje_texto = recognizer.recognize_google(audio_msg, language="es-PE").strip()
                    print(f"[WhatsApp] Mensaje escuchado: '{mensaje_texto}'")
                    
                    if not mensaje_texto:
                        return "No logré captar el mensaje. Envío cancelado."
                        
                    bot = WhatsAppBot.get_instance()
                    ocultar_ventana()
                    
                    def notificar(m):
                        global current_msg, current_state
                        current_state = "speaking"
                        current_msg = m
                        hablar_backend(m)
                        current_state = "processing"
                        
                    notificar(f"Enviando mensaje a {contacto_escuchado}...")
                    bot.enviar_mensaje(contacto_escuchado, mensaje_texto, notificar_callback=notificar)
                    return f"Mensaje enviado con éxito a {contacto_escuchado}."
                except Exception as e:
                    return f"Error en el proceso de envío de WhatsApp: {e}"
            else:
                # Fallback: abrir la aplicación en general
                exito, msg = abrir_aplicacion("whatsapp")
                return msg
    
    # 3. Apagar o Reiniciar la PC (Permisos de Sistema completos)
    elif any(x in comando for x in [
        "apagar pc", "apagar computadora", "apagar la pc", "apagar la computadora",
        "apagar laptop", "apagar la laptop", "apagar el laptop", "apagar ordenador", "apagar el ordenador",
        "apaga pc", "apaga computadora", "apaga la pc", "apaga la computadora",
        "apaga laptop", "apaga la laptop", "apaga el laptop", "apaga ordenador", "apaga el ordenador"
    ]):
        subprocess.Popen("shutdown /s /t 20", shell=True)
        return "Apagando la computadora en 20 segundos. Di 'cancelar apagado' para detenerlo."
        
    elif "cancelar apagado" in comando or "cancela el apagado" in comando:
        subprocess.Popen("shutdown /a", shell=True)
        return "Apagado del sistema cancelado."
        
    elif any(x in comando for x in [
        "reiniciar pc", "reiniciar la pc", "reiniciar computadora", "reiniciar la computadora",
        "reiniciar laptop", "reiniciar la laptop", "reiniciar el laptop", "reiniciar ordenador", "reiniciar el ordenador",
        "reinicia pc", "reinicia la pc", "reinicia computadora", "reinicia la computadora",
        "reinicia laptop", "reinicia la laptop", "reinicia el laptop", "reinicia ordenador", "reinicia el ordenador"
    ]):
        subprocess.Popen("shutdown /r /t 20", shell=True)
        return "Reiniciando la computadora en 20 segundos. Di 'cancelar apagado' para detenerlo."

    # 4. Cerrar aplicaciones
    elif any(re.search(r"\b" + re.escape(verbo) + r"\b", comando) for verbo in ["cierraa", "cierre", "cierra", "cerrar", "cierres", "quitar", "quita"]):
        # Limpiar el comando para obtener la aplicación
        verbos_limpieza = ["cierraa", "cierre", "cierra", "cerrar", "cierres", "quitar", "quita", "la", "el", "los", "las"]
        verbos_limpieza.sort(key=len, reverse=True)
        
        app_name = comando
        for verbo in verbos_limpieza:
            app_name = re.sub(r"\b" + re.escape(verbo) + r"\b", "", app_name)
        app_name = re.sub(r'\s+', ' ', app_name).strip()
        
        if app_name:
            # Soportar cierre múltiple (ej: "cierra whatsapp y google")
            nombres = [n.strip() for n in re.split(r'\by\b|,', app_name) if n.strip()]
            if len(nombres) > 1:
                exitos = []
                for n in nombres:
                    exito, msg = cerrar_aplicacion_usuario(n)
                    if exito:
                        exitos.append(n)
                if exitos:
                    return f"Cerrando {', '.join(exitos)}."
                else:
                    return "No encontré ninguno de esos procesos activos."
            else:
                exito, msg = cerrar_aplicacion_usuario(app_name)
                return msg
        else:
            return "Por favor, dime qué aplicación deseas cerrar."

    # Control de reproducción de música (Siguiente, Pausar/Reproducir, Anterior)
    elif any(x in comando for x in ["cambia la canción", "cambia la cancion", "siguiente canción", "siguiente cancion", "cambiar canción", "cambiar cancion", "cambiar de canción", "cambiar de cancion", "siguiente video", "siguiente vídeo", "siguiente"]):
        try:
            import ctypes
            ctypes.windll.user32.keybd_event(0xB0, 0, 0, 0)
            ctypes.windll.user32.keybd_event(0xB0, 0, 2, 0)
            return "Pasando a la siguiente canción."
        except Exception as e:
            return f"Error al cambiar de canción: {e}"
            
    elif any(x in comando for x in ["pausa", "pausar", "detén el video", "deten el video", "detén la música", "deten la música", "reanudar", "reproducir la música", "reproduce la música", "reproducir el video", "reproduce el video", "reproducir", "reproduce", "play", "ponle play", "dale play", "pon pausa", "dale pausa", "ponle pausa"]):
        exito, msg = reproducir_pausar_youtube()
        return msg
            
    elif any(x in comando for x in ["anterior canción", "anterior cancion", "anterior video", "retroceder"]):
        try:
            import ctypes
            ctypes.windll.user32.keybd_event(0xB2, 0, 0, 0)
            ctypes.windll.user32.keybd_event(0xB2, 0, 2, 0)
            return "Volviendo a la canción anterior."
        except Exception as e:
            return f"Error al volver a la canción anterior: {e}"

    # Configurar Clave API de Gemini por voz
    elif "configura mi clave api" in comando or "guardar mi clave api" in comando or "clave api" in comando:
        partes = comando.replace("configura mi clave api de gemini", "").replace("guardar mi clave api de gemini", "").replace("configura mi clave api", "").replace("guardar mi clave api", "").replace("clave api de gemini", "").replace("clave api", "").replace("de gemini", "").strip()
        if len(partes) > 10:
            try:
                ruta_env = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
                with open(ruta_env, "w", encoding="utf-8") as f:
                    f.write(f"GEMINI_API_KEY={partes}\n")
                os.environ["GEMINI_API_KEY"] = partes
                global GEMINI_ACTIVO
                import google.generativeai as genai
                genai.configure(api_key=partes)
                GEMINI_ACTIVO = True
                return f"Clave API de Gemini guardada y activada con éxito, {nombre_usuario}. Ahora podemos conversar usando inteligencia artificial avanzada."
            except Exception as e:
                return f"Error al guardar la clave API: {e}"
        else:
            return "Por favor, especifica una clave API válida diciendo: 'clave api [tu clave]'."

    # 4. Creación de Carpetas
    elif "crea una carpeta" in comando or "crear carpeta" in comando:
        partes = comando.split("llamada")
        if len(partes) > 1:
            nombre_carpeta = partes[1].split("en")[0].strip()
            # Destino predeterminado: Escritorio
            ruta_destino = os.path.expandvars(r"%USERPROFILE%\Desktop")
            if "descargas" in comando:
                ruta_destino = os.path.expandvars(r"%USERPROFILE%\Downloads")
            elif "documentos" in comando:
                ruta_destino = os.path.expandvars(r"%USERPROFILE%\Documents")
                
            ruta_completa = os.path.join(ruta_destino, nombre_carpeta)
            try:
                os.makedirs(ruta_completa, exist_ok=True)
                return f"Carpeta '{nombre_carpeta}' creada con éxito."
            except Exception as e:
                return f"Error al crear carpeta: {e}"
        else:
            return "Por favor, especifica el nombre de la carpeta diciendo 'llamada [nombre]'."

    # 5. Cálculos Matemáticos
    elif any(x in comando for x in ["cuánto es", "calcula", "suma", "resta", "multiplica", "divide"]):
        expresion = comando.replace("cuánto es", "").replace("calcula", "").replace("por", "*").replace("entre", "/").replace("mas", "+").replace("más", "+").replace("menos", "-").strip()
        safe_chars = "0123456789+-*/(). "
        expresion_filtrada = "".join(c for c in expresion if c in safe_chars)
        if expresion_filtrada.strip():
            try:
                resultado = eval(expresion_filtrada)
                return f"El resultado es {resultado}."
            except Exception:
                pass

    # Calibrar Micrófono por voz
    elif any(x in comando for x in ["calibra el micrófono", "calibrar micrófono", "calibra el microfono", "calibrar microfono", "calibrar el micro", "calibra el micro"]):
        if recognizer and source:
            try:
                # Cambiar de estado a calibrando
                current_state = "processing"
                current_msg = "Calibrando micrófono..."
                hablar_backend("Por favor, guarda silencio durante dos segundos para calibrar el micrófono.")
                import time
                time.sleep(0.5)
                # Calibrar
                recognizer.adjust_for_ambient_noise(source, duration=2.0)
                # Margen de seguridad del 35% sobre el ruido de fondo medido
                recognizer.energy_threshold = int(recognizer.energy_threshold * 1.35)
                if recognizer.energy_threshold < 250:
                    recognizer.energy_threshold = 250
                elif recognizer.energy_threshold > 1000:
                    recognizer.energy_threshold = 1000
                print(f"[Sistema] Recalibrado completado. Nuevo umbral: {recognizer.energy_threshold}")
                return f"Calibración completada con éxito. El nuevo umbral de sensibilidad es {recognizer.energy_threshold}."
            except Exception as e:
                return f"No pude calibrar el micrófono: {e}"
        else:
            return "No puedo calibrar el micrófono en este momento porque no estoy en una sesión de voz activa."

    # 6. Hora y Fecha
    elif "hora" in comando or "qué hora es" in comando:
        return obtener_hora_espanol()
    elif "fecha" in comando or "qué día" in comando or "fecha de hoy" in comando:
        return obtener_fecha_espanol()

    # 7. Reproducir Música (YouTube)
    elif any(x in comando for x in ["reproduce", "reproducir", "pon la cancion", "pon la canción", "pon el video", "pon el vídeo", "poner", "pon"]) or ("busca" in comando and "youtube" in comando):
        cancion = comando.replace("reproduce", "").replace("reproducir", "").replace("pon la cancion", "").replace("pon la canción", "").replace("pon el video", "").replace("pon el vídeo", "").replace("poner", "").replace("pon", "").replace("busca", "").replace("en youtube", "").strip()
        if not cancion:
            return f"{nombre_usuario}, por favor dígame qué canción desea buscar."
        ocultar_ventana()
        buscar_en_youtube(cancion)
        return f"Buscando {cancion} en YouTube."

    # 8. Búsqueda en Google (General)
    elif "busca" in comando or "buscar" in comando or "investiga" in comando:
        consulta = comando.replace("busca", "").replace("buscar", "").replace("investiga", "").replace("en google", "").strip()
        if not consulta:
            return "Por favor, dime qué deseas buscar."
        ocultar_ventana()
        # Lanzar la apertura de Google de forma asíncrona para que no bloquee la respuesta de voz
        threading.Thread(target=buscar_en_google, args=(consulta,), daemon=True).start()
        
        # Buscar el fragmento o resumen para responder por voz
        respuesta_web = obtener_respuesta_web(consulta)
        if respuesta_web:
            return f"He encontrado esto: {respuesta_web}"
        return f"Buscando {consulta} en Google."

    # 9. Abrir Aplicaciones del Sistema (Fijas o del Menú de Inicio)
    elif "abre" in comando or "abrir" in comando:
        app_name = comando.replace("abre", "").replace("abrir", "").strip()
        ocultar_ventana()
        # Soportar apertura múltiple (ej: "abre whatsapp y google")
        nombres = [n.strip() for n in re.split(r'\by\b|,', app_name) if n.strip()]
        if len(nombres) > 1:
            exitos = []
            for n in nombres:
                exito, msg = abrir_aplicacion(n)
                if exito:
                    exitos.append(n)
            if exitos:
                return f"Abriendo {', '.join(exitos)}."
            else:
                return "No pude abrir ninguna de esas aplicaciones."
        else:
            exito, msg = abrir_aplicacion(app_name)
            return msg
        
    # 10. Saludos
    elif any(x in comando for x in ["hola", "buenos días", "buenas tardes", "buenas noches"]):
        return f"Hola {nombre_usuario}, estoy en línea y listo para ayudarle. ¿Qué desea hacer hoy?"

    # 11. Fallback Conversacional o Búsqueda Directa
    else:
        # 1. Intentar conversación local prediseñada (para chistes, saludos, preguntas comunes)
        respuesta_conversacion = conversar_local(comando)
        if respuesta_conversacion:
            return respuesta_conversacion

        # 2. Intentar responder con Gemini si está activo
        respuesta_gemini = procesar_con_gemini(comando)
        if respuesta_gemini:
            return respuesta_gemini
            
        # 3. Si nada funciona, buscar en Google como última instancia reactiva
        print(f"[Sistema] Comando desconocido '{comando}'. Realizando búsqueda web.")
        ocultar_ventana()
        # Lanzar la apertura de Google de forma asíncrona para que no bloquee la respuesta de voz
        threading.Thread(target=buscar_en_google, args=(comando,), daemon=True).start()
        
        # Buscar el fragmento o resumen para responder por voz
        respuesta_web = obtener_respuesta_web(comando)
        if respuesta_web:
            return f"He encontrado lo siguiente: {respuesta_web}"
        return f"No encontré un comando local para '{comando}', así que lo he buscado en Google."

def distancia_levenshtein(s1, s2):
    if len(s1) < len(s2):
        return distancia_levenshtein(s2, s1)
    if len(s2) == 0:
        return len(s1)
    
    fila_previa = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        fila_actual = [i + 1]
        for j, c2 in enumerate(s2):
            inserciones = fila_previa[j + 1] + 1
            eliminaciones = fila_actual[j] + 1
            sustituciones = fila_previa[j] + (c1 != c2)
            fila_actual.append(min(inserciones, eliminaciones, sustituciones))
        fila_previa = fila_actual
        
    return fila_previa[-1]

# ==================== BUCLE PRINCIPAL DE VOZ EN BACKEND ====================

def loop_voz_completo():
    global current_state, current_msg
    log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jarvis_voz.log")
    
    def log_voz(msg_log):
        ahora_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(log_path, "a", encoding="utf-8") as lf:
                lf.write(f"[{ahora_str}] {msg_log}\n")
        except Exception as e:
            print(f"Error escribiendo log: {e}")

    log_voz("Iniciando bucle de voz...")
    ControlVolumen.inicializar()
    if not VOZ_DISPONIBLE:
        log_voz("Error: Dependencias de voz (pyaudio/speech_recognition) ausentes.")
        print("[Voz Backend] Error: Dependencias de voz (pyaudio/speech_recognition) ausentes.")
        return

    recognizer = sr.Recognizer()
    recognizer.dynamic_energy_threshold = False   # Deshabilitar ajuste dinámico para evitar sordera por ruido de ventilador/viento
    recognizer.energy_threshold = 300             # Sensibilidad base inicial
    
    # Configuración de tiempos para una escucha fluida y sin cortes prematuros
    recognizer.pause_threshold = 0.8              # Terminar de escuchar después de 0.8 segundos de silencio (más rápido y responsivo)
    recognizer.non_speaking_duration = 0.6         # Mantener una cola de silencio razonable (default 0.5)
    
    microphone = sr.Microphone()
    
    # Mantener el micrófono abierto de forma continua para evitar bloqueos del sistema
    with microphone as source:
        log_voz("Calibrando nivel de ruido ambiente...")
        print("[Voz Backend] Calibrando nivel de ruido ambiente...")
        # Calibrar durante 2.0 segundos para estimar mejor el ruido constante del ventilador de la laptop
        recognizer.adjust_for_ambient_noise(source, duration=2.0)
        # Margen de seguridad del 35% por encima del ruido medido
        recognizer.energy_threshold = int(recognizer.energy_threshold * 1.35)
        
        # Limitar el umbral de calibración para evitar quedar sordo o hipersensible
        if recognizer.energy_threshold > 1000:
            recognizer.energy_threshold = 1000
        elif recognizer.energy_threshold < 250:
            recognizer.energy_threshold = 250
            
        log_voz(f"Calibración completada. Umbral de energía inicial: {recognizer.energy_threshold}")
        print(f"[Voz Backend] Sistemas de voz listos (Umbral: {recognizer.energy_threshold})")
        
        while True:
            # Asegurar que el volumen del sistema se restaura al volver al modo de espera
            ControlVolumen.restaurar()
            
            # Forzar un umbral de energía mínimo para evitar hipersensibilidad
            if recognizer.energy_threshold < 250:
                recognizer.energy_threshold = 250
            current_state = "idle"
            current_msg = "Sistemas listos. Di 'Jarvis'..."
            
            try:
                print("[Voz Backend] Esperando palabra clave...")
                # Aumentamos phrase_time_limit a 4.5 para evitar que se corte si se habla lento
                audio = recognizer.listen(source, timeout=None, phrase_time_limit=4.5)
                
                try:
                    texto = recognizer.recognize_google(audio, language="es-PE").lower()
                    log_voz(f"Escuchado (espera): '{texto}'")
                    print(f"[Voz Backend] Escuchado (espera): '{texto}'")
                    
                    wake_detected = False
                    matched_wake = ""
                    
                    # Analizar palabra por palabra usando un enfoque híbrido (diccionario, distancia Levenshtein y patrón fonético)
                    texto_limpio = re.sub(r'[^\w\s]', '', texto)
                    palabras_texto = texto_limpio.split()
                    
                    for palabra in palabras_texto:
                        palabra_lower = palabra.strip()
                        if not palabra_lower:
                            continue
                            
                        # 1. Búsqueda exacta en diccionario de variantes fonéticas
                        if palabra_lower in WAKE_WORDS:
                            wake_detected = True
                            matched_wake = palabra
                            break
                            
                        # 2. Levenshtein para variaciones imprevistas (distancia <= 2 de "jarvis")
                        if distancia_levenshtein(palabra_lower, "jarvis") <= 2:
                            wake_detected = True
                            matched_wake = palabra
                            break
                            
                        # 3. Patrón fonético genérico para homófonos de Jarvis
                        patron_fonetico = r'^[jhygchlds]?[aeiou][rl]?[vb]i[sz]$'
                        if re.match(patron_fonetico, palabra_lower):
                            wake_detected = True
                            matched_wake = palabra
                            break
                            
                    if wake_detected:
                        log_voz(f"¡WAKE WORD DETECTADA! (Coincidencia: '{matched_wake}')")
                        print(f"[Voz Backend] ¡WAKE WORD DETECTADA! (Coincidencia: '{matched_wake}')")
                        # Silenciar el audio del sistema inmediatamente para evitar que se capte el sonido del video
                        ControlVolumen.silenciar(True)
                        # Restaurar la ventana flotante de forma segura en el hilo de la interfaz
                        restaurar_ventana()
                        
                        try:
                            # Comprobar si hay una orden directa integrada en el saludo (ej: "Jarvis abre Word")
                            frase_sin_wake = texto.replace(matched_wake, "").strip()
                            
                            # Obtener nombre dinámico del usuario de la BD
                            db = cargar_base_datos()
                            nombre_usuario = obtener_nombre_usuario()
                            ahora = datetime.datetime.now()
                            
                            ha_pasado_un_dia = False
                            last_use_str = db.get("last_use_time")
                            if last_use_str:
                                try:
                                    last_use_dt = datetime.datetime.fromisoformat(last_use_str)
                                    if (ahora - last_use_dt).total_seconds() >= 86400 or ahora.date() > last_use_dt.date():
                                        ha_pasado_un_dia = True
                                except Exception:
                                    pass
                            
                            # Guardar la fecha del uso actual en la base de datos
                            db["last_use_time"] = ahora.isoformat()
                            db["usage_count"] = db.get("usage_count", 0) + 1
                            guardar_base_datos(db)
                            
                            # Validar si la frase tiene sentido como comando directo usando palabras clave
                            es_orden_directa = False
                            if len(frase_sin_wake) > 2:
                                # Lista de palabras clave de acciones de Jarvis
                                keywords_accion = [
                                    "abre", "abrir", "cierra", "cerrar", "apágate", "apagate", "apagar", "apaga", 
                                    "reiniciar", "reinicia", "busca", "buscar", "reproduce", "reproducir", "pon", "poner", 
                                    "lee", "leer", "revisa", "revisar", "escribe", "escribir", "manda", "mandar", "envía", "enviar", 
                                    "cuánto", "cuanto", "calcula", "calcular", "crea", "crear", "calibra", "calibrar", 
                                    "siguiente", "anterior", "pausa", "pausar", "reanuda", "reanudar", "play", "stop", 
                                    "hora", "fecha", "día", "dia", "chiste", "funciones", "ayuda", "quién", "quien", "qué", "que",
                                    "cómo", "como", "gracias", "configura", "guardar", "hola", "buenos", "buenas", "buen", "chao", "adiós", "adios"
                                ]
                                for kw in keywords_accion:
                                    if re.search(r"\b" + re.escape(kw) + r"\b", frase_sin_wake):
                                        es_orden_directa = True
                                        break
                                        
                            if es_orden_directa:
                                # Procesar orden directa inmediatamente
                                log_voz(f"Orden directa detectada: '{frase_sin_wake}'")
                                print(f"[Voz Backend] Orden directa detectada: '{frase_sin_wake}'")
                                current_state = "processing"
                                current_msg = "Procesando orden..."
                                
                                respuesta = ejecutar_orden_backend(frase_sin_wake, recognizer=recognizer, source=source)
                                log_voz(f"Respuesta a orden directa: '{respuesta}'")
                                
                                resp_lower = respuesta.lower()
                                if any(x in resp_lower for x in ["abriendo", "buscando", "iniciando", "buscado", "encontrado"]):
                                    ocultar_ventana()
                                    
                                current_state = "speaking"
                                current_msg = respuesta
                                hablar_backend(respuesta)
                            else:
                                # Saludo condicional
                                if ha_pasado_un_dia:
                                    saludo = f"Hola {nombre_usuario}, ha pasado un día desde que nos vimos. ¿Qué haremos hoy?"
                                else:
                                    saludo = f"¿Qué vamos a hacer hoy, {nombre_usuario}?"
                                    
                                log_voz(f"Saludando al usuario: '{saludo}'")
                                current_state = "speaking"
                                current_msg = saludo
                                hablar_backend(saludo)
                                    
                                # Bucle interactivo para volver a preguntar hasta que se entienda la orden
                                intentos_fallidos = 0
                                while True:
                                    current_state = "listening"
                                    current_msg = "Escuchando orden..."
                                    print("[Voz Backend] Escuchando comando de orden...")
                                    
                                    ControlVolumen.silenciar(True)
                                    try:
                                        audio_orden = recognizer.listen(source, timeout=6.0, phrase_time_limit=10.0)
                                        current_state = "processing"
                                        current_msg = "Procesando orden..."
                                        
                                        orden = recognizer.recognize_google(audio_orden, language="es-PE").lower()
                                        log_voz(f"Orden escuchada: '{orden}'")
                                        print(f"[Voz Backend] Orden detectada: '{orden}'")
                                        
                                        # Permitir la cancelación explícita
                                        if any(x in orden for x in ["cancela", "cancelar", "nada", "olvídalo", "olvidalo", "no importa"]):
                                            cancel_msg = "Entendido, cancelación procesada."
                                            log_voz("Orden cancelada por el usuario.")
                                            current_state = "speaking"
                                            current_msg = cancel_msg
                                            hablar_backend(cancel_msg)
                                            break
                                            
                                        respuesta = ejecutar_orden_backend(orden, recognizer=recognizer, source=source)
                                        log_voz(f"Respuesta a orden: '{respuesta}'")
                                        
                                        resp_lower = respuesta.lower()
                                        if any(x in resp_lower for x in ["abriendo", "buscando", "iniciando", "buscado", "encontrado"]):
                                            ocultar_ventana()
                                            
                                        current_state = "speaking"
                                        current_msg = respuesta
                                        hablar_backend(respuesta)
                                        break
                                        
                                    except sr.WaitTimeoutError:
                                        log_voz("Timeout esperando orden.")
                                        intentos_fallidos += 1
                                        if intentos_fallidos >= 2:
                                            fail_msg = "No he escuchado ninguna orden. Regresaré al modo de espera."
                                            current_state = "speaking"
                                            current_msg = fail_msg
                                            hablar_backend(fail_msg)
                                            break
                                        fail_msg = "¿Puedes volver a repetirlo?"
                                        current_state = "speaking"
                                        current_msg = fail_msg
                                        hablar_backend(fail_msg)
                                    except sr.UnknownValueError:
                                        log_voz("No se entendió la orden (UnknownValueError).")
                                        intentos_fallidos += 1
                                        if intentos_fallidos >= 2:
                                            fail_msg = "No logré entender la orden. Regresaré al modo de espera."
                                            current_state = "speaking"
                                            current_msg = fail_msg
                                            hablar_backend(fail_msg)
                                            break
                                        fail_msg = "¿Puedes volver a repetirlo?"
                                        current_state = "speaking"
                                        current_msg = fail_msg
                                        hablar_backend(fail_msg)
                                    finally:
                                        ControlVolumen.restaurar()
                        finally:
                            # Asegurar la restauración del volumen al finalizar la interacción
                            ControlVolumen.restaurar()
                                
                except sr.UnknownValueError:
                    log_voz("Audio detectado pero no reconocido (UnknownValueError).")
                except sr.RequestError as e:
                    log_voz(f"Error de red en reconocimiento: {e}")
                    print(f"[Voz Backend] Error de red en reconocimiento: {e}")
                    threading.Event().wait(3)
            except Exception as e:
                log_voz(f"Error en bucle interno de voz: {e}")
                print(f"[Voz Backend] Error en bucle interno: {e}")
                threading.Event().wait(2)

# ==================== CONFIGURACIÓN DE BACKEND FLASK ====================

app = Flask(__name__, template_folder='templates', static_folder='static')
CORS(app)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/status', methods=['GET'])
def get_status():
    """Retorna el estado de Jarvis para actualizar la UI visual flotante"""
    global current_state, current_msg
    return jsonify({
        "state": current_state,
        "msg": current_msg
    })

@app.route('/api/minimize', methods=['POST'])
def api_minimize():
    """Minimiza la ventana flotante de Jarvis"""
    ocultar_ventana()
    return jsonify({"status": "ok"})

@app.route('/api/restore', methods=['POST'])
def api_restore():
    """Restaura y enfoca la ventana de Jarvis ya activa"""
    restaurar_ventana()
    return jsonify({"status": "ok"})

@app.route('/api/close', methods=['POST'])
def api_close():
    """Cierra la aplicación de Jarvis completamente"""
    threading.Thread(target=cerrar_aplicacion).start()
    return jsonify({"status": "ok"})

def registrar_en_inicio():
    """Crea un acceso directo (.lnk) o .bat en la carpeta de Inicio de Windows para lanzar Jarvis"""
    try:
        startup_dir = os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup")
        bat_path = os.path.join(startup_dir, "jarvis_startup.bat")
        lnk_path = os.path.join(startup_dir, "jarvis_startup.lnk")
        
        is_frozen = getattr(sys, 'frozen', False)
        if is_frozen:
            target_path = sys.executable
            arguments = ""
            working_dir = os.path.dirname(sys.executable)
            ico_path = os.path.join(working_dir, "static", "jarvis_logo.ico")
        else:
            script_path = os.path.abspath(__file__)
            target_path = sys.executable.lower().replace("python.exe", "pythonw.exe")
            arguments = f'"{script_path}"'
            working_dir = os.path.dirname(script_path)
            ico_path = os.path.join(working_dir, "static", "jarvis_logo.ico")

        try:
            import win32com.client # type: ignore
            # Eliminar .bat antiguo para evitar doble ejecución si usamos acceso directo
            if os.path.exists(bat_path):
                try:
                    os.remove(bat_path)
                except Exception:
                    pass
                
            if not os.path.exists(lnk_path):
                shell = win32com.client.Dispatch("WScript.Shell")
                shortcut = shell.CreateShortCut(lnk_path)
                shortcut.TargetPath = target_path
                shortcut.Arguments = arguments
                shortcut.WorkingDirectory = working_dir
                if os.path.exists(ico_path):
                    shortcut.IconLocation = ico_path
                elif is_frozen:
                    shortcut.IconLocation = target_path # En .exe compilado el icono está embebido
                shortcut.WindowStyle = 7 # Minimized
                shortcut.Save()
                print(f"[Sistema] Auto-registro completado con acceso directo e icono: {lnk_path}")
        except (ImportError, Exception) as e:
            # Fallback a archivo .bat si win32com no está instalado o falla
            if os.path.exists(lnk_path):
                try:
                    os.remove(lnk_path)
                except Exception:
                    pass
            if is_frozen:
                bat_content = f'@echo off\ncd /d "{working_dir}"\nstart "" /min "{target_path}"\n'
            else:
                bat_content = f'@echo off\ncd /d "{working_dir}"\nstart "" /min "{target_path}" {arguments}\n'
            if not os.path.exists(bat_path):
                with open(bat_path, "w", encoding="utf-8") as f:
                    f.write(bat_content)
                print(f"[Sistema] Auto-registro completado en Inicio (Fallback .bat): {bat_path}")
    except Exception as e:
        print(f"[Sistema] Error al registrar en inicio: {e}")

def iniciar_servidor():
    app.run(host="127.0.0.1", port=5000, debug=False)

def configurar_transparencia(window):
    """Callback para aplicar transparencia real y click-through a nivel del Form de Windows"""
    def aplicar():
        import time
        form = None
        for _ in range(30): # Esperar hasta 3 segundos (30 iteraciones de 100ms)
            form = window.native
            if form is not None:
                break
            time.sleep(0.1)
            
        if form is None:
            print("[Transparencia] Error: Window native sigue siendo None. Mostrando fallback.")
            window.show()
            return
            
        try:
            import clr
            clr.AddReference('System.Drawing')
            clr.AddReference('System.Windows.Forms')
            from System import Action # type: ignore
            from System.Drawing import Color, Icon # type: ignore
            
            # Obtener y guardar el HWND nativo del Form de Jarvis para controles Win32
            global hwnd_jarvis
            try:
                hwnd_jarvis = int(form.Handle.ToInt64())
                print(f"[Transparencia] HWND de Jarvis obtenido correctamente: {hwnd_jarvis}")
            except Exception as ex:
                print(f"[Transparencia] Error al obtener el HWND: {ex}")
                
            def aplicar_estilos():
                # Color.Magenta es el color de transparencia para la ventana
                form.BackColor = Color.Magenta
                form.TransparencyKey = Color.Magenta
                
                # Cargar y aplicar el icono personalizado de Jarvis en la barra de tareas
                base_dir = os.path.dirname(os.path.abspath(__file__))
                ico_path = os.path.join(base_dir, "static", "jarvis_logo.ico")
                if os.path.exists(ico_path):
                    try:
                        form.Icon = Icon(ico_path)
                    except Exception as ex:
                        print(f"[Transparencia] No se pudo cargar el icono del Form: {ex}")
                
                # Mostrar la ventana ahora que la transparencia está lista (evita el flash morado)
                form.Show()
                
            form.Invoke(Action(aplicar_estilos))
            print("[Transparencia] Ventana sin fondo configurada y mostrada.")
        except Exception as e:
            print(f"[Transparencia] Error al aplicar transparencia de ventana: {e}")
            window.show()

    threading.Thread(target=aplicar, daemon=True).start()

if __name__ == "__main__":
    # Comprobar si ya existe una instancia de Jarvis corriendo en el puerto 5000
    import urllib.request
    try:
        req = urllib.request.Request("http://127.0.0.1:5000/api/restore", data=b"", method="POST")
        with urllib.request.urlopen(req, timeout=1.0) as response:
            if response.status == 200:
                print("[Sistema] Jarvis ya está corriendo. Se ha solicitado restaurar la ventana activa. Saliendo...")
                sys.exit(0)
    except Exception:
        # Si falla (conexión rechazada), es que no hay ninguna instancia activa. Continuamos.
        pass

    # Registrar Jarvis en el inicio del sistema Windows
    registrar_en_inicio()

    # 1. Iniciar servidor Flask en hilo secundario
    t_server = threading.Thread(target=iniciar_servidor, daemon=True)
    t_server.start()
    
    # 2. Iniciar bucle de escucha interactivo en hilo secundario
    if VOZ_DISPONIBLE:
        t_voice = threading.Thread(target=loop_voz_completo, daemon=True)
        t_voice.start()
    else:
        print("[Error] No se puede correr la voz nativa. Faltan librerías.")
        
    # 3. Levantar la ventana de escritorio transparente y sin bordes en el hilo principal
    threading.Event().wait(1.0)
    print("\n[Escritorio] Iniciando widget flotante de J.A.R.V.I.S. Core...")
    
    window = webview.create_window(
        'J.A.R.V.I.S. Core Overlay',
        'http://127.0.0.1:5000',
        width=950,
        height=600,
        frameless=True,       # Sin bordes de ventana Windows
        transparent=True,     # Ventana completamente transparente
        on_top=True,          # Siempre arriba de todo
        background_color='#000000',
        hidden=True           # Crear oculta para evitar el flash morado
    )
    # Definir ruta de almacenamiento persistente para cookies y localStorage en AppData del usuario,
    # resolviendo problemas de permisos de escritura cuando se ejecuta al inicio del sistema.
    storage_path = os.path.join(os.path.expandvars(r"%APPDATA%"), "JarvisWebView")
    if not os.path.exists(storage_path):
        try:
            os.makedirs(storage_path)
        except Exception:
            import tempfile
            storage_path = tempfile.gettempdir()
            
    webview.start(configurar_transparencia, window, private_mode=False, storage_path=storage_path)





import os
import time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

class WhatsAppBot:
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        self.driver = None
        # Almacenar perfil de Chrome en el directorio del proyecto Jarvis para persistir la sesión
        self.user_data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "whatsapp_session")
        os.makedirs(self.user_data_dir, exist_ok=True)

    def asegurar_conexion(self, notificar_callback=None):
        """Asegura que el navegador Chrome esté levantado, cargado en WhatsApp Web y logueado."""
        if self.driver is not None:
            try:
                # Verificar si el navegador sigue vivo ejecutando un comando simple
                _ = self.driver.title
            except Exception:
                print("[WhatsApp] Conexión de navegador inactiva o cerrada. Reiniciando driver...")
                self.driver = None

        if self.driver is None:
            if notificar_callback:
                notificar_callback("Iniciando navegador seguro para WhatsApp...")
            
            options = webdriver.ChromeOptions()
            options.add_argument(f"--user-data-dir={self.user_data_dir}")
            options.add_argument("--disable-notifications")
            options.add_argument("--disable-popup-blocking")
            options.add_argument("--disable-extensions")
            options.add_argument("--log-level=3")
            
            try:
                # Usar Selenium Manager integrado (Selenium 4.6+) que es nativo, rápido y no se bloquea
                self.driver = webdriver.Chrome(options=options)
            except Exception as e:
                raise Exception(f"No se pudo inicializar Google Chrome. Asegúrate de tenerlo instalado: {e}")

            self.driver.get("https://web.whatsapp.com")
            
            # Bucle de validación de inicio de sesión / espera de código QR
            timeout = 100
            start_time = time.time()
            qr_notificado = False
            
            while time.time() - start_time < timeout:
                try:
                    # Comprobar si ya cargó la pantalla principal de chats
                    chats_exist = self.driver.find_elements(By.XPATH, '//div[@id="pane-side"] | //div[@role="grid"]')
                    if chats_exist:
                        print("[WhatsApp] Sesión de WhatsApp iniciada correctamente.")
                        if qr_notificado and notificar_callback:
                            notificar_callback("Inicio de sesión exitoso. Sistemas de WhatsApp en línea.")
                        try:
                            self.driver.minimize_window()
                        except Exception:
                            pass
                        return True
                    
                    # Comprobar si el código QR está en pantalla pidiendo escaneo
                    qr_exist = self.driver.find_elements(By.XPATH, '//canvas[@aria-label="Scan me!"] | //div[@data-testid="qrcode"]')
                    if qr_exist and not qr_notificado:
                        qr_notificado = True
                        aviso = "Por favor, escanea el código QR en la ventana de Chrome que he abierto para sincronizar tu WhatsApp."
                        print(f"[WhatsApp] {aviso}")
                        if notificar_callback:
                            notificar_callback(aviso)
                        try:
                            self.driver.maximize_window()
                            self.driver.restore_window()
                        except Exception:
                            pass
                except Exception:
                    pass
                time.sleep(2.5)
                
            raise Exception("Tiempo de espera para iniciar sesión en WhatsApp superado.")

    def enviar_mensaje_desktop(self, contacto, mensaje):
        """Envia un mensaje usando el cliente oficial de WhatsApp Desktop instalado en Windows."""
        import subprocess
        import time
        import ctypes
        
        # Intentar cargar librerías de pywin32 para control de ventana avanzado
        try:
            import win32gui
            import win32con
            import win32process
            import win32com.client
            import win32api
            PYWIN32_DISPONIBLE = True
        except ImportError:
            PYWIN32_DISPONIBLE = False
            
        EnumWindows = ctypes.windll.user32.EnumWindows
        EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.c_int)
        GetWindowText = ctypes.windll.user32.GetWindowTextW
        GetWindowTextLength = ctypes.windll.user32.GetWindowTextLengthW
        IsWindowVisible = ctypes.windll.user32.IsWindowVisible
        
        def buscar_ventana_whatsapp():
            hwnd_found = None
            def foreach_window(hwnd, lParam):
                nonlocal hwnd_found
                # Buscamos ventanas que tengan "whatsapp" como título exacto
                length = GetWindowTextLength(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    GetWindowText(hwnd, buff, length + 1)
                    title = buff.value.lower()
                    if title == "whatsapp":
                        if PYWIN32_DISPONIBLE:
                            try:
                                style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
                                # Evitar helper windows de Windows que no tienen barra de título (WS_CAPTION)
                                if not (style & win32con.WS_CAPTION):
                                    return True
                            except Exception:
                                pass
                        hwnd_found = hwnd
                        return False
                return True
            EnumWindows(EnumWindowsProc(foreach_window), 0)
            return hwnd_found

        def forzar_primer_plano(hwnd):
            """Trae la ventana al frente de forma muy robusta usando pywin32 o Win32 APIs nativas."""
            # 1. Asegurar estado restaurado / visible
            if PYWIN32_DISPONIBLE:
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                else:
                    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
            else:
                ctypes.windll.user32.ShowWindow(hwnd, 9) # SW_RESTORE
                
            time.sleep(0.3)
            
            # 2. Intentar establecer foco directo
            try:
                if PYWIN32_DISPONIBLE:
                    win32gui.SetForegroundWindow(hwnd)
                    win32gui.SetActiveWindow(hwnd)
                    return True
                else:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                    return True
            except Exception:
                pass
                
            # 3. Intentar el truco de simular tecla ALT para burlar restricciones de foco de Windows
            try:
                if PYWIN32_DISPONIBLE:
                    shell = win32com.client.Dispatch("WScript.Shell")
                    shell.SendKeys('%') # Envía ALT de forma segura
                    win32gui.SetForegroundWindow(hwnd)
                    win32gui.SetActiveWindow(hwnd)
                    return True
            except Exception as e:
                print(f"[WhatsApp Foco] Error con SendKeys: {e}")
                
            # 4. Intentar acoplado de hilos (AttachThreadInput)
            try:
                hwnd_foreground = ctypes.windll.user32.GetForegroundWindow()
                if hwnd_foreground != hwnd:
                    thread_foreground = ctypes.windll.user32.GetWindowThreadProcessId(hwnd_foreground, None)
                    thread_current = ctypes.windll.kernel32.GetCurrentThreadId()
                    
                    if PYWIN32_DISPONIBLE:
                        win32process.AttachThreadInput(thread_current, thread_foreground, True)
                        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                        win32gui.SetForegroundWindow(hwnd)
                        win32gui.SetActiveWindow(hwnd)
                        win32process.AttachThreadInput(thread_current, thread_foreground, False)
                    else:
                        ctypes.windll.user32.AttachThreadInput(thread_current, thread_foreground, True)
                        ctypes.windll.user32.ShowWindow(hwnd, 9)
                        ctypes.windll.user32.SetForegroundWindow(hwnd)
                        ctypes.windll.user32.AttachThreadInput(thread_current, thread_foreground, False)
                    return True
            except Exception as e:
                print(f"[WhatsApp Foco] Error con AttachThreadInput: {e}")
                
            # Fallback simple final
            try:
                ctypes.windll.user32.SetForegroundWindow(hwnd)
                return True
            except Exception:
                return False

        hwnd_whatsapp = buscar_ventana_whatsapp()
        ya_abierto = hwnd_whatsapp is not None

        if not ya_abierto:
            # 1. Intentar abrir WhatsApp Desktop usando el protocolo del sistema
            try:
                print("[WhatsApp Desktop] Lanzando aplicación nativa...")
                subprocess.Popen("explorer.exe whatsapp:", shell=True)
            except Exception as e:
                print(f"[WhatsApp Desktop] Error al lanzar protocolo: {e}")
                return False
                
            # Esperar a que la ventana aparezca (hasta 8 segundos)
            start_wait = time.time()
            while time.time() - start_wait < 8.0:
                hwnd_whatsapp = buscar_ventana_whatsapp()
                if hwnd_whatsapp:
                    break
                time.sleep(0.5)
                
            if not hwnd_whatsapp:
                print("[WhatsApp Desktop] No se detectó la ventana de WhatsApp abierta tras arrancar.")
                return False
                
            # Esperar tiempo adicional para que cargue la interfaz inicial de chats
            time.sleep(3.5)
        else:
            print("[WhatsApp Desktop] La aplicación ya está abierta. Enfocando...")

        # Traer al frente
        forzar_primer_plano(hwnd_whatsapp)
        
        # Esperar hasta 2.0 segundos a que la ventana de WhatsApp sea la activa en primer plano
        active_ok = False
        for _ in range(20):
            if ctypes.windll.user32.GetForegroundWindow() == hwnd_whatsapp:
                active_ok = True
                break
            time.sleep(0.1)
            
        time.sleep(0.5) # Margen de seguridad adicional para inicialización de foco
            
        # Definir simulación de teclado
        keybd_event = ctypes.windll.user32.keybd_event
        VK_CONTROL = 0x11
        VK_N = 0x4E
        VK_RETURN = 0x0D
        VK_V = 0x56
        VK_DOWN = 0x28
        VK_ESCAPE = 0x1B
        VK_A = 0x41
        VK_BACK = 0x08
        VK_MENU = 0x12
        VK_SHIFT = 0x10
        KEYEVENTF_KEYUP = 0x0002
        
        # Liberar posibles teclas modificadoras que se hayan quedado pulsadas en el sistema
        keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.05)
        
        # Copiar texto al portapapeles de manera segura con reintentos y verificación
        def copiar_al_portapapeles(texto):
            import time
            for _ in range(10): # Reintentar hasta 10 veces si está ocupado
                try:
                    import win32clipboard
                    win32clipboard.OpenClipboard()
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardText(texto, win32clipboard.CF_UNICODETEXT)
                    # Verificar la escritura leyendo el valor de vuelta
                    val = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                    win32clipboard.CloseClipboard()
                    if val == texto:
                        return True
                except Exception as ex:
                    print(f"[Portapapeles] Error al copiar (reintentando...): {ex}")
                    time.sleep(0.1)
            try:
                # Fallback PowerShell sin dependencias externas
                process = subprocess.Popen(['powershell', '-NoProfile', '-Command', 'Set-Clipboard'], 
                                         stdin=subprocess.PIPE, text=True)
                process.communicate(input=texto)
                time.sleep(0.4)
                return True
            except Exception:
                return False
        
        # A. Limpiar cualquier estado anterior con ESCAPE
        keybd_event(VK_ESCAPE, 0, 0, 0)
        time.sleep(0.05)
        keybd_event(VK_ESCAPE, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.3)
        
        # B. Abrir panel de nuevo chat para buscar solo en la lista de contactos
        keybd_event(VK_CONTROL, 0, 0, 0)
        keybd_event(VK_N, 0, 0, 0)
        time.sleep(0.05)
        keybd_event(VK_N, 0, KEYEVENTF_KEYUP, 0)
        keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(1.5) # Esperar a que cargue el panel de nuevo chat
        
        # Limpiar cualquier texto pre-existente en la caja de búsqueda (Ctrl+A -> Backspace)
        keybd_event(VK_CONTROL, 0, 0, 0)
        keybd_event(VK_A, 0, 0, 0)
        time.sleep(0.05)
        keybd_event(VK_A, 0, KEYEVENTF_KEYUP, 0)
        keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.15)
        keybd_event(VK_BACK, 0, 0, 0)
        time.sleep(0.05)
        keybd_event(VK_BACK, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.4)
        
        # C. Copiar y pegar el nombre del contacto
        if not copiar_al_portapapeles(contacto):
            print("[WhatsApp Desktop] Falló al copiar contacto al portapapeles.")
            return False
            
        keybd_event(VK_CONTROL, 0, 0, 0)
        keybd_event(VK_V, 0, 0, 0)
        time.sleep(0.05)
        keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
        keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(2.0) # Esperar a que busque y filtre el listado
        
        # D. Seleccionar el contacto en la lista.
        # Bajamos una posición con Flecha Abajo para marcar el primer contacto filtrado.
        keybd_event(VK_DOWN, 0, 0, 0)
        time.sleep(0.1)
        keybd_event(VK_DOWN, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.4)
        
        # Presionamos ENTER para abrir la conversación de dicho contacto
        keybd_event(VK_RETURN, 0, 0, 0)
        time.sleep(0.05)
        keybd_event(VK_RETURN, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(3.0) # Esperar a que se abra el chat y se auto-enfoque la caja de mensaje
        
        # E. Si hay mensaje, copiarlo, pegarlo y enviarlo
        if mensaje:
            if not copiar_al_portapapeles(mensaje):
                print("[WhatsApp Desktop] Falló al copiar mensaje al portapapeles.")
                return False
            time.sleep(0.3) # Permitir que el portapapeles se asiente
                
            keybd_event(VK_CONTROL, 0, 0, 0)
            keybd_event(VK_V, 0, 0, 0)
            time.sleep(0.05)
            keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
            keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.8)
            
            # ENTER para enviar
            keybd_event(VK_RETURN, 0, 0, 0)
            time.sleep(0.05)
            keybd_event(VK_RETURN, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.8)
            
            # F. Limpiar el filtro de búsqueda para dejar la interfaz limpia
            keybd_event(VK_ESCAPE, 0, 0, 0)
            time.sleep(0.05)
            keybd_event(VK_ESCAPE, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.3)
            
        print(f"[WhatsApp Desktop] Operación completada para el contacto '{contacto}' con éxito.")
        return True

    def enviar_mensaje(self, contacto, mensaje, notificar_callback=None):
        """Busca un contacto y le envía un mensaje. Si 'mensaje' está vacío, solo abre el chat."""
        if notificar_callback:
            notificar_callback("Intentando enviar mensaje vía WhatsApp Desktop...")
        
        try:
            exito_desktop = self.enviar_mensaje_desktop(contacto, mensaje)
            if exito_desktop:
                if notificar_callback:
                    notificar_callback("Mensaje enviado por WhatsApp Desktop con éxito.")
                return True
        except Exception as e:
            print(f"[WhatsApp] Falló el intento con WhatsApp Desktop: {e}. Probando fallback web...")
            
        if notificar_callback:
            notificar_callback("WhatsApp Desktop no disponible o falló. Usando WhatsApp Web...")
        
        self.asegurar_conexion(notificar_callback)
        
        try:
            # Buscar cuadro de búsqueda en el sidebar de chats
            search_selectors = [
                '//div[@contenteditable="true"][@data-tab="3"]',
                '//div[@contenteditable="true"][@role="textbox"]',
                '//div[@id="side"]//div[@contenteditable="true"]',
                '//div[@role="textbox"]'
            ]
            
            search_box = None
            for sel in search_selectors:
                try:
                    search_box = WebDriverWait(self.driver, 6).until(
                        EC.presence_of_element_located((By.XPATH, sel))
                    )
                    break
                except Exception:
                    continue
                    
            if search_box is None:
                raise Exception("No logré encontrar la caja de búsqueda en WhatsApp Web.")
                
            # Limpiar cuadro de búsqueda y escribir nombre de contacto
            search_box.click()
            search_box.send_keys(Keys.CONTROL + "a")
            search_box.send_keys(Keys.BACKSPACE)
            time.sleep(0.5)
            search_box.send_keys(contacto)
            time.sleep(1.8) # Esperar a que se filtren los contactos
            
            # Confirmar selección con ENTER
            search_box.send_keys(Keys.ENTER)
            time.sleep(1.5) # Esperar a que abra el chat
            
            # Si no hay mensaje que mandar (es una acción de apertura/lectura)
            if not mensaje or mensaje.strip() == "":
                print(f"[WhatsApp] Chat de '{contacto}' abierto de forma pasiva.")
                return True
                
            # Buscar cuadro de escritura del mensaje en el chat abierto
            msg_selectors = [
                '//div[@contenteditable="true"][@data-tab="10"]',
                '//footer//div[@contenteditable="true"]',
                '//div[@contenteditable="true"][@role="textbox" and contains(@title, "Escribe")]',
                '//div[@contenteditable="true"][@role="textbox"]'
            ]
            
            message_box = None
            for sel in msg_selectors:
                try:
                    message_box = WebDriverWait(self.driver, 6).until(
                        EC.element_to_be_clickable((By.XPATH, sel))
                    )
                    break
                except Exception:
                    continue
                    
            if message_box is None:
                raise Exception(f"No pude ubicar la caja de escritura para el contacto '{contacto}'.")
                
            # Escribir y enviar el mensaje
            message_box.send_keys(mensaje)
            time.sleep(0.5)
            message_box.send_keys(Keys.ENTER)
            time.sleep(1.0)
            
            print(f"[WhatsApp] Mensaje enviado a '{contacto}': {mensaje}")
            try:
                self.driver.minimize_window()
            except Exception:
                pass
            return True
            
        except Exception as e:
            print(f"[WhatsApp] Error en enviar_mensaje: {e}")
            raise e

    def obtener_conversaciones(self, limite=5, notificar_callback=None):
        """Lee los últimos chats del sidebar, indicando el contacto, último mensaje y cantidad de no leídos."""
        self.asegurar_conexion(notificar_callback)
        
        try:
            WebDriverWait(self.driver, 8).until(
                EC.presence_of_element_located((By.XPATH, '//div[@id="pane-side"] | //div[@role="grid"]'))
            )
            
            chat_selectors = [
                '//div[@data-testid="chat-list-item"]',
                '//div[@role="row"]',
                '//div[contains(@class, "lhggkp7q")]'
            ]
            
            chats = []
            for sel in chat_selectors:
                chats = self.driver.find_elements(By.XPATH, sel)
                if chats:
                    break
                    
            if not chats:
                return []
                
            lista_chats = []
            for i, chat in enumerate(chats[:limite]):
                try:
                    # Obtener nombre del contacto
                    span_nombre = chat.find_element(By.XPATH, './/span[@title] | .//span[@dir="auto"]')
                    nombre = span_nombre.get_attribute("title") or span_nombre.text
                    
                    # Obtener último mensaje
                    ultimo_msg = ""
                    try:
                        msg_el = chat.find_element(By.XPATH, './/span[@data-testid="last-msg-status"]/following-sibling::span | .//div[contains(@class, "hy5e6y8y")]//span | .//span[contains(@class, "copyable-text")]')
                        ultimo_msg = msg_el.text
                    except Exception:
                        try:
                            msg_el = chat.find_element(By.XPATH, './/div[contains(@class, "v13p5161")]')
                            ultimo_msg = msg_el.text
                        except Exception:
                            pass
                            
                    # Obtener no leídos
                    no_leidos = 0
                    try:
                        badge_el = chat.find_element(By.XPATH, './/span[@aria-label and contains(translate(@aria-label, "NO LEÍDO", "no leído"), "no leíd")]')
                        badge_text = badge_el.text or badge_el.get_attribute("aria-label")
                        digits = "".join(c for c in badge_text if c.isdigit())
                        no_leidos = int(digits) if digits else 1
                    except Exception:
                        pass
                        
                    if nombre:
                        lista_chats.append({
                            "contacto": nombre,
                            "ultimo_mensaje": ultimo_msg,
                            "no_leidos": no_leidos
                        })
                except Exception as e:
                    print(f"Error procesando chat {i} de la lista: {e}")
                    continue
                    
            return lista_chats
            
        except Exception as e:
            print(f"[WhatsApp] Error al obtener conversaciones: {e}")
            raise e

    def leer_conversacion_contacto(self, contacto, limite=5, notificar_callback=None):
        """Abre la conversación de un contacto y extrae los últimos mensajes."""
        self.asegurar_conexion(notificar_callback)
        
        try:
            # Abrir el chat (pasando mensaje vacío)
            self.enviar_mensaje(contacto, "", notificar_callback)
            
            # Esperar a que carguen los mensajes en la ventana de chat activa
            WebDriverWait(self.driver, 8).until(
                EC.presence_of_element_located((By.XPATH, '//div[contains(@class, "message-in")] | //div[contains(@class, "message-out")] | //div[@data-testid="msg-container"]'))
            )
            
            bubble_selectors = [
                '//div[contains(@class, "message-in")] | //div[contains(@class, "message-out")]',
                '//div[@data-testid="msg-container"]'
            ]
            
            bubbles = []
            for sel in bubble_selectors:
                bubbles = self.driver.find_elements(By.XPATH, sel)
                if bubbles:
                    break
                    
            if not bubbles:
                return []
                
            mensajes = []
            # Tomar los últimos `limite` mensajes
            for b in bubbles[-limite:]:
                try:
                    b_class = b.get_attribute("class") or ""
                    b_testid = b.get_attribute("data-testid") or ""
                    
                    es_mio = False
                    if "message-out" in b_class or "out" in b_testid:
                        es_mio = True
                        
                    text_el = b.find_element(By.XPATH, './/span[contains(@class, "selectable-text")] | .//span[contains(@class, "copyable-text")] | .//div[contains(@class, "copyable-text")]')
                    texto = text_el.text
                    
                    mensajes.append({
                        "es_mio": es_mio,
                        "texto": texto
                    })
                except Exception:
                    continue
                    
            try:
                self.driver.minimize_window()
            except Exception:
                pass
            return mensajes
            
        except Exception as e:
            print(f"[WhatsApp] Error al leer conversación de {contacto}: {e}")
            raise e

    def cerrar(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None

if __name__ == "__main__":
    # Test manual rápido desde consola
    import sys
    print("Iniciando prueba de WhatsApp Bot...")
    bot = WhatsAppBot.get_instance()
    try:
        if "--test" in sys.argv:
            bot.asegurar_conexion(lambda m: print(f"NOTIFICACIÓN: {m}"))
            print("Lista de últimos chats:")
            conversaciones = bot.obtener_conversaciones(3)
            for c in conversaciones:
                print(f"- {c['contacto']} | Último: {c['ultimo_mensaje']} | No leídos: {c['no_leidos']}")
            bot.cerrar()
            print("Prueba completada con éxito.")
    except Exception as ex:
        print(f"Error durante prueba: {ex}")
        bot.cerrar()

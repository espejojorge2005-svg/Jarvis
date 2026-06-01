import sys
import os
import pyttsx3
import winsound
import struct

def hablar(texto):
    # Generar nombres de archivos en la carpeta de ejecución para evitar colisiones
    base_dir = os.path.dirname(os.path.abspath(__file__))
    temp_file = os.path.join(base_dir, "temp_orig.wav")
    temp_mod = os.path.join(base_dir, "temp_mod.wav")
    
    try:
        engine = pyttsx3.init()
        # Hablar más rápido (240 wpm) ya que al bajar la frecuencia de muestreo se reduce la velocidad
        engine.setProperty('rate', 240)
        
        # Buscar la voz en español (Sabina) para una correcta pronunciación en español
        voces = engine.getProperty('voices')
        voz_es = None
        for v in voces:
            if "spanish" in v.name.lower() or "es-mx" in v.id.lower() or "es-es" in v.id.lower() or "sabina" in v.name.lower():
                voz_es = v.id
                break
                
        if voz_es:
            engine.setProperty('voice', voz_es)
            
        # Guardar en archivo temporal
        engine.save_to_file(texto, temp_file)
        engine.runAndWait()
        
        # Cerrar el motor pyttsx3 para liberar el archivo WAV temporal
        del engine
        
        # Esperar y verificar si el archivo está liberado por el motor de voz (evitando sharing violations)
        import time
        archivo_listo = False
        for _ in range(75):
            if os.path.exists(temp_file):
                try:
                    with open(temp_file, "r+b") as f:
                        pass
                    archivo_listo = True
                    break
                except IOError:
                    time.sleep(0.02)
            else:
                time.sleep(0.02)
        
        # Modificar la cabecera del archivo WAV para bajar el tono (hacerlo grave, masculino y robótico)
        if archivo_listo and os.path.exists(temp_file):
            with open(temp_file, "rb") as f:
                data = bytearray(f.read())
                
            if len(data) > 44:
                # Byte 24-27: Sample Rate (Hz)
                original_rate = struct.unpack("<I", data[24:28])[0]
                # Bajar el tono un 22% (factor 0.78) para transformar la voz femenina en masculina y robótica
                new_rate = int(original_rate * 0.78)
                data[24:28] = struct.pack("<I", new_rate)
                
                # Byte 28-31: Byte Rate
                byte_rate = struct.unpack("<I", data[28:32])[0]
                new_byte_rate = int(byte_rate * 0.78)
                data[28:32] = struct.pack("<I", new_byte_rate)
                
                with open(temp_mod, "wb") as f_out:
                    f_out.write(data)
                
                # Reproducir sonido modificado de forma síncrona
                winsound.PlaySound(temp_mod, winsound.SND_FILENAME)
            else:
                winsound.PlaySound(temp_file, winsound.SND_FILENAME)
    except Exception as e:
        print(f"Error: {e}")
        try:
            if os.path.exists(temp_file):
                winsound.PlaySound(temp_file, winsound.SND_FILENAME)
        except:
            pass
    finally:
        # Limpieza de archivos temporales
        try:
            if os.path.exists(temp_file):
                os.remove(temp_file)
        except:
            pass
        try:
            if os.path.exists(temp_mod):
                os.remove(temp_mod)
        except:
            pass

if __name__ == "__main__":
    if len(sys.argv) > 1:
        texto_completo = " ".join(sys.argv[1:])
        hablar(texto_completo)

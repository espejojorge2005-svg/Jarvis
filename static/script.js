/* ==========================================
   J.A.R.V.I.S. HUD DYNAMIC LOGIC & RENDERING
   ========================================== */

document.addEventListener('DOMContentLoaded', () => {
    // Elementos del DOM
    const hudContainer = document.getElementById('jarvis-hud');
    const statusTextEl = document.getElementById('status-text');
    const btnMinimize = document.getElementById('btn-minimize');
    const btnClose = document.getElementById('btn-close');
    const btnSettings = document.getElementById('btn-settings');
    const btnSettingsClose = document.getElementById('btn-settings-close');
    const settingsModal = document.getElementById('settings-modal');
    const swatches = document.querySelectorAll('.swatch');
    const dynamicColorsCheckbox = document.getElementById('dynamic-colors');
    const uiModeRadios = document.getElementsByName('ui-mode');

    // Estado global en el frontend
    let currentState = 'idle';
    let currentMsg = '';

    // Helpers seguros para localStorage (evita colapsar en pythonw/startup si WebView2 no tiene permisos de escritura en system32)
    function safeGetItem(key) {
        try {
            return localStorage.getItem(key);
        } catch (e) {
            console.warn("localStorage.getItem falló:", e);
            return null;
        }
    }

    function safeSetItem(key, value) {
        try {
            localStorage.setItem(key, value);
        } catch (e) {
            console.warn("localStorage.setItem falló:", e);
        }
    }

    // Configuración de audio
    let audioCtx = null;
    function playBeep(frequency, type, duration, volume = 0.06) {
        try {
            if (!audioCtx) {
                audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            }
            if (audioCtx.state === 'suspended') {
                audioCtx.resume();
            }
            const osc = audioCtx.createOscillator();
            const gain = audioCtx.createGain();
            
            osc.type = type;
            osc.frequency.value = frequency;
            
            gain.gain.setValueAtTime(volume, audioCtx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.00001, audioCtx.currentTime + duration);
            
            osc.connect(gain);
            gain.connect(audioCtx.destination);
            
            osc.start();
            osc.stop(audioCtx.currentTime + duration);
        } catch (e) {
            console.debug("Audio Error:", e);
        }
    }

    // Abrir / Cerrar Configuración
    if (btnSettings) {
        btnSettings.addEventListener('click', (e) => {
            e.stopPropagation();
            playBeep(600, 'sine', 0.1, 0.05);
            settingsModal.classList.add('active');
        });
    }

    if (btnSettingsClose) {
        btnSettingsClose.addEventListener('click', (e) => {
            e.stopPropagation();
            playBeep(500, 'sine', 0.08, 0.05);
            settingsModal.classList.remove('active');
        });
    }

    if (settingsModal) {
        settingsModal.addEventListener('click', (e) => {
            if (e.target === settingsModal) {
                playBeep(500, 'sine', 0.08, 0.05);
                settingsModal.classList.remove('active');
            }
        });
    }

    // Mapa de colores RGB para renderizadores
    const themeColorsRgb = {
        cyan: '0, 229, 255',
        red: '255, 42, 42',
        green: '0, 255, 102',
        gold: '255, 170, 0',
        purple: '212, 0, 255'
    };

    // Cambiar Tema de Color
    swatches.forEach(swatch => {
        swatch.addEventListener('click', () => {
            const theme = swatch.getAttribute('data-theme');
            playBeep(700, 'sine', 0.08, 0.04);
            
            // Actualizar clase activa en swatches
            swatches.forEach(s => s.classList.remove('active'));
            swatch.classList.add('active');
            
            // Actualizar clase de tema en el contenedor HUD
            // Remover otros temas primero
            Object.keys(themeColorsRgb).forEach(t => {
                hudContainer.classList.remove(`theme-${t}`);
            });
            hudContainer.classList.add(`theme-${theme}`);
            
            safeSetItem('jarvis-color-theme', theme);
        });
    });

    // Cambiar Modo de Interfaz (Dashboard / Flotante)
    uiModeRadios.forEach(radio => {
        radio.addEventListener('change', () => {
            const mode = radio.value;
            playBeep(650, 'sine', 0.1, 0.05);
            if (mode === 'floating') {
                hudContainer.classList.add('floating-mode');
            } else {
                hudContainer.classList.remove('floating-mode');
            }
            safeSetItem('jarvis-ui-mode', mode);
        });
    });

    // Cambiar Comportamiento de Color (Dinámico vs Fijo)
    if (dynamicColorsCheckbox) {
        dynamicColorsCheckbox.addEventListener('change', () => {
            playBeep(650, 'sine', 0.08, 0.04);
            if (dynamicColorsCheckbox.checked) {
                hudContainer.classList.remove('static-colors');
                safeSetItem('jarvis-dynamic-colors', 'true');
            } else {
                hudContainer.classList.add('static-colors');
                safeSetItem('jarvis-dynamic-colors', 'false');
            }
        });
    }

    // Cargar configuraciones de LocalStorage
    function cargarConfiguracion() {
        // 1. Modo de interfaz
        const savedMode = safeGetItem('jarvis-ui-mode');
        if (savedMode) {
            uiModeRadios.forEach(radio => {
                if (radio.value === savedMode) {
                    radio.checked = true;
                    if (savedMode === 'floating') {
                        hudContainer.classList.add('floating-mode');
                    } else {
                        hudContainer.classList.remove('floating-mode');
                    }
                }
            });
        }

        // 2. Tema de color
        const savedTheme = safeGetItem('jarvis-color-theme');
        if (savedTheme && themeColorsRgb[savedTheme]) {
            swatches.forEach(swatch => {
                if (swatch.getAttribute('data-theme') === savedTheme) {
                    swatches.forEach(s => s.classList.remove('active'));
                    swatch.classList.add('active');
                }
            });
            Object.keys(themeColorsRgb).forEach(t => {
                hudContainer.classList.remove(`theme-${t}`);
            });
            hudContainer.classList.add(`theme-${savedTheme}`);
        }

        // 3. Colores dinámicos
        const savedDynamic = safeGetItem('jarvis-dynamic-colors');
        if (savedDynamic !== null) {
            const isDynamic = savedDynamic === 'true';
            if (dynamicColorsCheckbox) {
                dynamicColorsCheckbox.checked = isDynamic;
            }
            if (isDynamic) {
                hudContainer.classList.remove('static-colors');
            } else {
                hudContainer.classList.add('static-colors');
            }
        }
    }

    // Ejecutar carga
    cargarConfiguracion();

    function playStateChime() {
        playBeep(784, 'sine', 0.1, 0.05); // G5
        setTimeout(() => {
            playBeep(988, 'sine', 0.2, 0.06); // B5
        }, 80);
    }

    // ----------------------------------------------------
    // MANEJADORES DE BOTONES DE VENTANA
    // ----------------------------------------------------
    if (btnMinimize) {
        btnMinimize.addEventListener('click', (e) => {
            e.stopPropagation();
            playBeep(440, 'sine', 0.1, 0.05);
            fetch('/api/minimize', { method: 'POST' }).catch(err => console.error(err));
        });
    }

    if (btnClose) {
        btnClose.addEventListener('click', (e) => {
            e.stopPropagation();
            playBeep(330, 'sine', 0.15, 0.08);
            fetch('/api/close', { method: 'POST' }).catch(err => console.error(err));
        });
    }

    // ----------------------------------------------------
    // RENDERIZADO DEL GLOBO 3D HOLOGRÁFICO (Canvas)
    // ----------------------------------------------------
    const globeCanvas = document.getElementById('globe-canvas');
    const globeCtx = globeCanvas.getContext('2d');
    
    const vertices = [];
    const latCount = 8;
    const lonCount = 12;
    const baseRadius = 100;
    
    // Generar vértices en una esfera 3D
    for (let i = 0; i <= latCount; i++) {
        const phi = (i * Math.PI) / latCount;
        for (let j = 0; j < lonCount; j++) {
            const theta = (j * 2 * Math.PI) / lonCount;
            const x = baseRadius * Math.cos(theta) * Math.sin(phi);
            const y = baseRadius * Math.sin(theta) * Math.sin(phi);
            const z = baseRadius * Math.cos(phi);
            vertices.push({ x, y, z });
        }
    }
    
    // Generar conexiones/bordes
    const edges = [];
    for (let i = 0; i <= latCount; i++) {
        for (let j = 0; j < lonCount; j++) {
            const idx1 = i * lonCount + j;
            const idx2 = i * lonCount + ((j + 1) % lonCount);
            if (idx1 < vertices.length && idx2 < vertices.length) {
                edges.push([idx1, idx2]);
            }
            const idx3 = (i + 1) * lonCount + j;
            if (idx3 < vertices.length) {
                edges.push([idx1, idx3]);
            }
        }
    }

    let angleX = 0.2;
    let angleY = 0.0;
    let globePulse = 0;

    function rotateX(p, rad) {
        const cos = Math.cos(rad);
        const sin = Math.sin(rad);
        return {
            x: p.x,
            y: p.y * cos - p.z * sin,
            z: p.y * sin + p.z * cos
        };
    }

    function rotateY(p, rad) {
        const cos = Math.cos(rad);
        const sin = Math.sin(rad);
        return {
            x: p.x * cos + p.z * sin,
            y: p.y,
            z: -p.x * sin + p.z * cos
        };
    }

    function renderGlobe() {
        globeCtx.clearRect(0, 0, globeCanvas.width, globeCanvas.height);
        
        const cx = globeCanvas.width / 2;
        const cy = globeCanvas.height / 2;
        const fov = 350;
        
        // Ajustar velocidad según el estado de Jarvis
        let speed = 0.006;
        let pulseAmp = 0;
        let mainColor = '0, 229, 255'; // Cyan por defecto
        
        if (currentState === 'listening') {
            speed = 0.003;
            pulseAmp = Math.sin(Date.now() * 0.008) * 4;
            mainColor = '0, 255, 102'; // Verde
        } else if (currentState === 'processing') {
            speed = 0.025; // Rotación rápida
            pulseAmp = Math.sin(Date.now() * 0.02) * 2;
            mainColor = '255, 170, 0'; // Dorado
        } else if (currentState === 'speaking') {
            speed = 0.008;
            pulseAmp = Math.sin(Date.now() * 0.015) * 8; // Pulsar con el habla
            mainColor = '212, 0, 255'; // Púrpura
        }

        // Si los colores dinámicos están desactivados, forzar el color del tema actual
        if (hudContainer.classList.contains('static-colors')) {
            const activeSwatch = document.querySelector('.swatch.active');
            if (activeSwatch) {
                const theme = activeSwatch.getAttribute('data-theme');
                mainColor = themeColorsRgb[theme] || '0, 229, 255';
            }
        }

        const currentRadius = baseRadius + pulseAmp;
        angleY += speed;
        angleX = 0.3 + Math.sin(Date.now() * 0.0005) * 0.15; // Oscilación suave

        const projected = [];
        vertices.forEach(v => {
            // Normalizar escala según pulso
            const normalV = {
                x: (v.x / baseRadius) * currentRadius,
                y: (v.y / baseRadius) * currentRadius,
                z: (v.z / baseRadius) * currentRadius
            };
            
            let r = rotateY(normalV, angleY);
            r = rotateX(r, angleX);
            
            const scale = fov / (fov + r.z);
            const px = r.x * scale + cx;
            const py = r.y * scale + cy;
            
            projected.push({ x: px, y: py, z: r.z, scale: scale });
        });

        // Dibujar las líneas de conexión
        edges.forEach(edge => {
            const p1 = projected[edge[0]];
            const p2 = projected[edge[1]];
            if (!p1 || !p2) return;
            
            globeCtx.beginPath();
            globeCtx.moveTo(p1.x, p1.y);
            globeCtx.lineTo(p2.x, p2.y);
            
            // Opacidad basada en la profundidad (Z-Index)
            const avgZ = (p1.z + p2.z) / 2;
            const opacity = 0.12 + (1 - (avgZ + currentRadius) / (2 * currentRadius)) * 0.58;
            
            globeCtx.strokeStyle = `rgba(${mainColor}, ${opacity})`;
            globeCtx.lineWidth = 0.8;
            globeCtx.stroke();
        });

        // Dibujar los nodos/vértices
        projected.forEach(p => {
            globeCtx.beginPath();
            globeCtx.arc(p.x, p.y, 2.2 * p.scale, 0, 2 * Math.PI);
            
            const opacity = 0.25 + (1 - (p.z + currentRadius) / (2 * currentRadius)) * 0.75;
            globeCtx.fillStyle = `rgba(255, 255, 255, ${opacity})`;
            
            globeCtx.shadowBlur = 5;
            globeCtx.shadowColor = `rgb(${mainColor})`;
            globeCtx.fill();
            globeCtx.shadowBlur = 0; // reset
        });

        requestAnimationFrame(renderGlobe);
    }

    // ----------------------------------------------------
    // RENDERIZADO DE LAS ONDAS DE VOZ SIMÉTRICAS
    // ----------------------------------------------------
    const waveCanvas = document.getElementById('wave-canvas');
    const waveCtx = waveCanvas.getContext('2d');
    let wavePhase = 0;

    function renderWaves() {
        waveCtx.clearRect(0, 0, waveCanvas.width, waveCanvas.height);
        
        const width = waveCanvas.width;
        const height = waveCanvas.height;
        const midY = height / 2;
        
        let amp = 2;       // Amplitud base (silencio / idle)
        let freq = 0.012;   // Frecuencia
        let speed = 0.05;   // Velocidad
        let waveCount = 2;  // Cantidad de ondas
        let mainColor = '0, 229, 255'; // Cyan
        
        if (currentState === 'listening') {
            amp = 14;
            freq = 0.028;
            speed = 0.18;
            waveCount = 4;
            mainColor = '0, 255, 102'; // Verde
        } else if (currentState === 'processing') {
            amp = 5;
            freq = 0.05;
            speed = 0.12;
            waveCount = 3;
            mainColor = '255, 170, 0'; // Dorado
        } else if (currentState === 'speaking') {
            // Pulse con el tiempo para simular habla real
            amp = 11 + Math.sin(Date.now() * 0.02) * 9;
            freq = 0.018;
            speed = 0.14;
            waveCount = 4;
            mainColor = '212, 0, 255'; // Púrpura
        }

        // Si los colores dinámicos están desactivados, forzar el color del tema actual
        if (hudContainer.classList.contains('static-colors')) {
            const activeSwatch = document.querySelector('.swatch.active');
            if (activeSwatch) {
                const theme = activeSwatch.getAttribute('data-theme');
                mainColor = themeColorsRgb[theme] || '0, 229, 255';
            }
        }

        // Dibujar múltiples capas de ondas
        for (let w = 0; w < waveCount; w++) {
            waveCtx.beginPath();
            const phaseOffset = w * Math.PI * 0.4 + wavePhase;
            const currentAmp = amp * (1 - w * 0.22);
            
            waveCtx.moveTo(0, midY);
            for (let x = 0; x < width; x++) {
                // Función de atenuación para que muera en los bordes exactamente como la imagen
                const edgeFade = Math.sin((x / width) * Math.PI);
                const y = midY + Math.sin(x * freq + phaseOffset) * currentAmp * edgeFade;
                waveCtx.lineTo(x, y);
            }
            
            const opacity = 0.15 + (1 - w * 0.22) * 0.55;
            waveCtx.strokeStyle = `rgba(${mainColor}, ${opacity})`;
            waveCtx.lineWidth = 1.0 + (1 - w * 0.2) * 1.5;
            waveCtx.stroke();
        }
        
        wavePhase += speed;
        requestAnimationFrame(renderWaves);
    }

    // ----------------------------------------------------
    // ACTUALIZACIÓN DE INTERFAZ Y SONIDOS
    // ----------------------------------------------------
    let lastState = 'idle';

    function updateVisuals(state, msg) {
        if (state !== lastState) {
            console.log(`[Estado] ${lastState.toUpperCase()} -> ${state.toUpperCase()}`);
            
            // Cambiar clases del contenedor HUD
            hudContainer.classList.remove('idle', 'listening', 'processing', 'speaking');
            hudContainer.classList.add(state);
            
            // Reproducir sonido retroalimentador
            if (state === 'listening') {
                playBeep(880, 'sine', 0.12, 0.04);
            } else if (state === 'speaking') {
                if (lastState === 'idle' || lastState === 'listening') {
                    playStateChime();
                }
            } else if (state === 'processing') {
                playBeep(1100, 'sine', 0.08, 0.03);
            }
            
            // Actualizar texto de estado
            if (state === 'idle') {
                statusTextEl.innerText = 'SISTEMAS LISTOS';
            } else if (state === 'listening') {
                statusTextEl.innerText = 'ESCUCHANDO...';
            } else if (state === 'processing') {
                statusTextEl.innerText = 'PROCESANDO...';
            } else if (state === 'speaking') {
                statusTextEl.innerText = 'HABLANDO...';
            }
            
            lastState = state;
        }

        // Si hay un mensaje largo en el estado de habla, podemos actualizarlo discretamente o dejar el estado estático
        currentState = state;
        currentMsg = msg;
    }

    // ----------------------------------------------------
    // POLLING PERIÓDICO AL BACKEND FLASK (Cada 120ms)
    // ----------------------------------------------------
    function checkStatus() {
        fetch('/api/status')
            .then(res => res.json())
            .then(data => {
                updateVisuals(data.state, data.msg);
            })
            .catch(err => {
                console.debug("Backend desconectado o reconectando...");
                updateVisuals('idle', 'Conexión interrumpida.');
            });
    }

    // Arrancar bucle de chequeo
    setInterval(checkStatus, 120);

    // Arrancar las animaciones de los lienzos Canvas
    renderGlobe();
    renderWaves();
});

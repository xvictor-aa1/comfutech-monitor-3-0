/**
 * Launcher — Frontend.
 *
 * Se comunica con el backend Python a través de
 * `window.pywebview.api.<method>`, expuesta por pywebview.
 */
(function () {
    'use strict';

    const DEBOUNCE_MS = 500;
    const state = {
        lastCheckedUrl: null,
        lastCheckOk: false,
        lastCheckResult: null,
        debounceTimer: null,
    };

    // ============================================================
    // DOM
    // ============================================================
    const $url = () => document.getElementById('server-url');
    const $connect = () => document.getElementById('btn-connect');
    const $recheck = () => document.getElementById('btn-recheck');
    const $panel = () => document.getElementById('status-panel');
    const $title = () => document.getElementById('status-title');
    const $message = () => document.getElementById('status-message');
    const $latency = () => document.getElementById('status-latency');

    // ============================================================
    // UI HELPERS
    // ============================================================
    function setStatus(kind, title, message, latencyMs) {
        const panel = $panel();
        const dot = panel.querySelector('.status-dot');
        const titleEl = $title();
        const msgEl = $message();
        const latEl = $latency();

        panel.classList.remove('is-ok', 'is-fail');
        dot.classList.remove('idle', 'checking', 'ok', 'fail');

        if (kind === 'ok') {
            panel.classList.add('is-ok');
            dot.classList.add('ok');
        } else if (kind === 'fail') {
            panel.classList.add('is-fail');
            dot.classList.add('fail');
        } else if (kind === 'checking') {
            dot.classList.add('checking');
        } else {
            dot.classList.add('idle');
        }

        titleEl.textContent = title || '';
        msgEl.textContent = message || '';
        latEl.textContent = (typeof latencyMs === 'number')
            ? latencyMs + ' ms'
            : '';
    }

    function setConnectEnabled(enabled) {
        const btn = $connect();
        if (btn) btn.disabled = !enabled;
    }

    // ============================================================
    // CHECK
    // ============================================================
    async function checkConnection() {
        const raw = ($url().value || '').trim();
        if (!raw) {
            setStatus('idle', 'Esperando dirección...',
                'La verificación es automática al cambiar la URL.');
            setConnectEnabled(false);
            state.lastCheckedUrl = null;
            state.lastCheckOk = false;
            return;
        }

        setStatus('checking', 'Verificando conexión...',
            'Conectando al servidor...', null);
        setConnectEnabled(false);

        try {
            const result = await window.pywebview.api.check_connection(raw);
            state.lastCheckedUrl = raw;
            state.lastCheckResult = result;

            if (result.ok) {
                state.lastCheckOk = true;
                setStatus('ok', 'Servidor disponible', result.message, result.latency_ms);
                setConnectEnabled(true);
            } else {
                state.lastCheckOk = false;
                setStatus('fail', 'Servidor no disponible',
                    result.message || 'No se pudo conectar.', result.latency_ms);
                setConnectEnabled(false);
            }
        } catch (e) {
            state.lastCheckOk = false;
            setStatus('fail', 'Error de verificación', e.message || String(e), null);
            setConnectEnabled(false);
        }
    }

    function scheduleCheck() {
        if (state.debounceTimer) {
            clearTimeout(state.debounceTimer);
        }
        // Si el usuario aún no ha cambiado la URL respecto al último
        // check, no hacemos nada extra.
        state.debounceTimer = setTimeout(() => {
            checkConnection();
        }, DEBOUNCE_MS);
    }

    // ============================================================
    // CONNECT
    // ============================================================
    async function connect() {
        const raw = ($url().value || '').trim();
        if (!raw) {
            showToast('warning', 'Introduce una dirección de servidor.');
            return;
        }

        const btn = $connect();
        const original = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Conectando...';

        try {
            // Python valida + guarda, pero NO navega.
            const result = await window.pywebview.api.connect(raw);

            if (!result.ok) {
                showToast('danger', '❌ ' + (result.error || 'Error conectando'));
                btn.disabled = false;
                btn.innerHTML = original;
                return;
            }

            // Navegación DESDE JS: pywebview ya retornó el resultado
            // al callback, así que el contexto JS actual ya no se
            // necesita. `window.location.href` navega limpiamente.
            window.location.href = result.url;
        } catch (e) {
            showToast('danger', '❌ Error: ' + (e.message || String(e)));
            btn.disabled = false;
            btn.innerHTML = original;
        }
    }

    // ============================================================
    // TOASTS
    // ============================================================
    function showToast(severity, message, delay = 5000) {
        const container = document.getElementById('toast-container');
        if (!container) return;
        const colors = {
            success: 'bg-success text-white',
            danger: 'bg-danger text-white',
            warning: 'bg-warning text-dark',
            info: 'bg-info text-white',
        };
        const icons = {
            success: 'bi-check-circle-fill',
            danger: 'bi-x-circle-fill',
            warning: 'bi-exclamation-triangle-fill',
            info: 'bi-info-circle-fill',
        };
        const id = 'toast-' + Date.now() + Math.random().toString(36).slice(2, 6);
        container.insertAdjacentHTML('beforeend', `
            <div id="${id}" class="toast" role="alert"
                 data-bs-autohide="true" data-bs-delay="${delay}">
                <div class="toast-header ${colors[severity] || colors.info}">
                    <i class="bi ${icons[severity] || icons.info} me-2"></i>
                    <strong class="me-auto">Aviso</strong>
                    <button type="button" class="btn-close btn-close-white ms-2"
                            data-bs-dismiss="toast"></button>
                </div>
                <div class="toast-body small">${message}</div>
            </div>
        `);
        const el = document.getElementById(id);
        if (el) new bootstrap.Toast(el).show();
    }

    // ============================================================
    // INIT
    // ============================================================
    async function init() {
        // ------------------------------------------------------------------
        // Pre-rellenar con la URL guardada.
        //
        // ⚠️ RACE EN WINFORMS: con `html=` en create_window, el HTML se
        // carga ANTES de que `_is_shown` sea True. La primera llamada
        // `get_saved_url()` puede disparar un callback-return en un
        // thread donde `_is_shown` aún es False → el callback JS nunca
        // se ejecuta → el Promise queda colgado para siempre.
        //
        // Solución: `Promise.race` con un timeout de 2s. Si
        // `get_saved_url()` no responde, se cae al fallback (input
        // vacío) y se continúa normalmente. El usuario puede escribir
        // la URL manualmente sin problema.
        // ------------------------------------------------------------------
        try {
            const saved = await Promise.race([
                window.pywebview.api.get_saved_url(),
                new Promise(resolve => setTimeout(() => resolve(null), 2000)),
            ]);
            if (saved && saved.ok && saved.url) {
                $url().value = saved.url;
            }
        } catch (e) {
            console.warn('get_saved_url falló (se ignora):', e);
        }

        // Listener: input con debounce
        $url().addEventListener('input', scheduleCheck);

        // Listener: Enter → conectar (si está habilitado)
        $url().addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                if (!$connect().disabled) connect();
                else scheduleCheck();
            }
        });

        // Listener: botón recheck (fuerza check inmediato)
        $recheck().addEventListener('click', () => {
            if (state.debounceTimer) clearTimeout(state.debounceTimer);
            checkConnection();
        });

        // Listener: botón conectar
        $connect().addEventListener('click', connect);

        // Auto-check inicial si hay URL guardada
        if ($url().value) {
            checkConnection();
        } else {
            setStatus('idle', 'Esperando dirección...',
                'Introduce la URL del servidor para comenzar.');
        }
    }

    // ============================================================
    // BOOTSTRAP DE pywebview
    // ============================================================
    if (window.pywebview && window.pywebview.api) {
        init();
    } else {
        window.addEventListener('pywebviewready', init);
    }
})();
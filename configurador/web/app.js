/**
 * Configurador — Frontend.
 *
 * Se comunica con el backend Python a través de
 * `window.pywebview.api.<method>`, expuesta por pywebview.
 *
 * No requiere build step ni frameworks: vanilla JS + Bootstrap 5.
 */
(function () {
    'use strict';

    // ============================================================
    // ESTADO
    // ============================================================
    const state = {
        data: null,       // config cargada (dict anidado)
        paths: null,      // rutas del proyecto
        dirty: false,     // cambios sin guardar
    };

    // ============================================================
    // TEMA
    // ============================================================
    function initTheme() {
        const toggle = document.getElementById('theme-toggle');
        if (!toggle) return;

        // Sync con el preload del <head>
        try {
            const stored = localStorage.getItem('cf-theme');
            if (stored === 'light' || stored === 'dark') {
                document.documentElement.setAttribute('data-bs-theme', stored);
            }
        } catch (e) {}

        toggle.addEventListener('click', () => {
            const current = document.documentElement.getAttribute('data-bs-theme');
            const next = current === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-bs-theme', next);
            try { localStorage.setItem('cf-theme', next); } catch (e) {}
        });
    }

    // ============================================================
    // LOAD / SAVE
    // ============================================================
    async function loadConfig() {
        try {
            const [paths, load] = await Promise.all([
                window.pywebview.api.get_paths(),
                window.pywebview.api.load(),
            ]);
            if (!load.ok) throw new Error(load.error || 'Error cargando');

            state.paths = paths;
            state.data = load.data;
            state.dirty = false;

            updatePathIndicator();
            populateForm();

            document.getElementById('loading-state').style.display = 'none';
            document.getElementById('config-form').style.display = 'block';
            document.getElementById('save-bar').style.display = 'flex';
            updateSaveInfo('Configuración cargada.');
        } catch (e) {
            showToast('danger', 'Error cargando configuración: ' + e.message);
        }
    }

    function updatePathIndicator() {
        const el = document.getElementById('path-indicator');
        if (!el || !state.paths) return;
        const exists = state.paths.system_toml_exists;
        const icon = exists ? 'check-circle-fill text-success' : 'exclamation-circle-fill text-warning';
        const suffix = exists ? '' : ' <small class="text-warning">(no existe, se creará al guardar)</small>';
        el.innerHTML = `
            <i class="bi bi-${icon}"></i>
            <code>${escapeHtml(state.paths.system_toml)}</code>${suffix}
        `;
    }

    function populateForm() {
        if (!state.data) return;
        document.querySelectorAll('[name]').forEach(input => {
            const value = getNestedValue(state.data, input.name);
            if (value === undefined) return;

            if (input.type === 'checkbox') {
                input.checked = Boolean(value);
            } else if (input.name === 'security.csrf_trusted_origins') {
                input.value = Array.isArray(value) ? value.join('\n') : '';
            } else {
                input.value = value;
            }
        });
        updateDBSections();
    }

    function collectFormData() {
        const data = state.data ? JSON.parse(JSON.stringify(state.data)) : {};
        document.querySelectorAll('[name]').forEach(input => {
            let value;
            if (input.type === 'checkbox') {
                value = input.checked;
            } else if (input.name === 'security.csrf_trusted_origins') {
                value = input.value
                    .split('\n')
                    .map(s => s.trim())
                    .filter(Boolean);
            } else if (input.type === 'number') {
                value = input.value === '' ? 0 : parseInt(input.value, 10);
            } else {
                value = input.value;
            }
            setNestedValue(data, input.name, value);
        });
        return data;
    }

    async function saveConfig() {
        try {
            const data = collectFormData();

            // 1) Validar
            const validation = await window.pywebview.api.validate(data);
            if (!validation.ok) {
                const errs = (validation.errors || [])
                    .map(e => `<li>${escapeHtml(e)}</li>`).join('');
                showToast(
                    'danger',
                    `<strong>Errores de validación:</strong>
                     <ul class="mb-0 mt-1 ps-3">${errs}</ul>`,
                    10000,
                );
                return;
            }

            // 2) Confirmar si hay warnings
            const warnings = validation.warnings || [];
            if (warnings.length > 0) {
                const msg = 'Advertencias:\n\n' + warnings.map(w => '• ' + w).join('\n\n')
                    + '\n\n¿Deseas guardar de todas formas?';
                if (!confirm(msg)) return;
            }

            // 3) Guardar
            const result = await window.pywebview.api.save(data);
            if (result.ok) {
                state.data = data;
                state.dirty = false;
                updateSaveInfo('Guardado correctamente.');
                showToast('success', `✅ ${result.message}`);
                if (result.backup_path) {
                    setTimeout(() => {
                        showToast('info', `Backup: <code>${escapeHtml(result.backup_path)}</code>`);
                    }, 500);
                }
                const paths = await window.pywebview.api.get_paths();
                state.paths = paths;
                updatePathIndicator();
            } else {
                showToast('danger', `❌ ${result.error}`);
            }
        } catch (e) {
            showToast('danger', 'Error al guardar: ' + e.message);
        }
    }

    async function reloadConfig() {
        if (state.dirty && !confirm('¿Descartar los cambios no guardados?')) return;
        await loadConfig();
    }

    async function generateSecretKey() {
        try {
            const resp = await window.pywebview.api.generate_secret_key();
            if (resp.ok) {
                const input = document.querySelector('[name="django.secret_key"]');
                if (input) {
                    input.value = resp.key;
                    markDirty();
                }
            }
        } catch (e) {
            showToast('danger', 'Error generando secret key: ' + e.message);
        }
    }

    async function testDbConnection() {
        try {
            const engine = document.getElementById('db_engine')?.value || 'mysql';
            const section = engine === 'sqlite' ? null : engine;
            if (!section) {
                showToast('info', 'SQLite no requiere test de red.');
                return;
            }
            const host = document.querySelector(`[name="database.${section}.host"]`)?.value;
            const port = parseInt(
                document.querySelector(`[name="database.${section}.port"]`)?.value, 10
            );
            if (!host || !port) {
                showToast('warning', 'Completa el host y el puerto primero.');
                return;
            }
            showToast('info', `Probando ${host}:${port}...`, 2000);
            const resp = await window.pywebview.api.test_db_connection(host, port);
            showToast(resp.ok ? 'success' : 'warning', resp.message);
        } catch (e) {
            showToast('danger', 'Error probando conexión: ' + e.message);
        }
    }

    // ============================================================
    // DB SECTIONS
    // ============================================================
    function updateDBSections() {
        const engine = (document.getElementById('db_engine')?.value || 'mysql').toLowerCase();
        const isPostgres = ['postgres', 'postgresql', 'psql'].includes(engine);
        document.querySelectorAll('[data-db-section]').forEach(el => {
            const sec = el.dataset.dbSection;
            const show =
                (engine === 'mysql' && sec === 'mysql') ||
                (isPostgres && sec === 'postgres') ||
                (engine === 'sqlite' && sec === 'sqlite');
            el.style.display = show ? 'block' : 'none';
        });
    }

    // ============================================================
    // HELPERS
    // ============================================================
    function getNestedValue(obj, path) {
        return path.split('.').reduce(
            (acc, key) => (acc && acc[key] !== undefined ? acc[key] : undefined),
            obj
        );
    }

    function setNestedValue(obj, path, value) {
        const parts = path.split('.');
        let cur = obj;
        for (let i = 0; i < parts.length - 1; i++) {
            if (!cur[parts[i]] || typeof cur[parts[i]] !== 'object') {
                cur[parts[i]] = {};
            }
            cur = cur[parts[i]];
        }
        cur[parts[parts.length - 1]] = value;
    }

    function togglePasswordVisibility(btn) {
        const input = btn.parentElement.querySelector('input');
        if (!input) return;
        const icon = btn.querySelector('i');
        if (input.type === 'password') {
            input.type = 'text';
            icon.classList.remove('bi-eye');
            icon.classList.add('bi-eye-slash');
        } else {
            input.type = 'password';
            icon.classList.remove('bi-eye-slash');
            icon.classList.add('bi-eye');
        }
    }

    function escapeHtml(s) {
        if (s === null || s === undefined) return '';
        return String(s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function markDirty() {
        state.dirty = true;
        updateSaveInfo('Cambios sin guardar.');
    }

    function updateSaveInfo(text) {
        const el = document.getElementById('save-info');
        if (el) el.textContent = text;
    }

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
        const titles = {
            success: 'Éxito',
            danger: 'Error',
            warning: 'Aviso',
            info: 'Info',
        };

        const id = 'toast-' + Date.now() + Math.random().toString(36).slice(2, 6);
        const html = `
            <div id="${id}" class="toast" role="alert"
                 data-bs-autohide="true" data-bs-delay="${delay}">
                <div class="toast-header ${colors[severity] || colors.info}">
                    <i class="bi ${icons[severity] || icons.info} me-2"></i>
                    <strong class="me-auto">${titles[severity] || 'Aviso'}</strong>
                    <button type="button" class="btn-close btn-close-white ms-2"
                            data-bs-dismiss="toast"></button>
                </div>
                <div class="toast-body small">${message}</div>
            </div>
        `;
        container.insertAdjacentHTML('beforeend', html);
        const el = document.getElementById(id);
        if (el) new bootstrap.Toast(el).show();
    }

    // ============================================================
    // INIT
    // ============================================================
    function init() {
        initTheme();

        if (window.pywebview && window.pywebview.api) {
            ready();
        } else {
            window.addEventListener('pywebviewready', ready);
            setTimeout(() => {
                if (window.pywebview && window.pywebview.api && !state.data) {
                    ready();
                }
            }, 500);
        }
    }

    function ready() {
        loadConfig();

        const form = document.getElementById('config-form');
        if (form) {
            form.addEventListener('input', markDirty);
            form.addEventListener('change', markDirty);
        }

        const engineSelect = document.getElementById('db_engine');
        if (engineSelect) {
            engineSelect.addEventListener('change', () => {
                updateDBSections();
                markDirty();
            });
        }

        window.addEventListener('beforeunload', (e) => {
            if (state.dirty) {
                e.preventDefault();
                e.returnValue = '';
            }
        });
    }

    // Exponer funciones usadas por `onclick=""` en el HTML
    window.generateSecretKey = generateSecretKey;
    window.saveConfig = saveConfig;
    window.reloadConfig = reloadConfig;
    window.togglePasswordVisibility = togglePasswordVisibility;
    window.testDbConnection = testDbConnection;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
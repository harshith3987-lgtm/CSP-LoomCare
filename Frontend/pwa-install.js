(function () {
  const DISMISS_KEY = 'loomcare_pwa_install_dismissed_at';
  const DISMISS_TTL_MS = 7 * 24 * 60 * 60 * 1000; // 7 days

  let deferredPrompt = null;

  function isStandalone() {
    return window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
  }

  function isIos() {
    const ua = window.navigator.userAgent || '';
    return /iPad|iPhone|iPod/.test(ua) && !window.MSStream;
  }

  function isDismissedRecently() {
    try {
      const ts = Number(localStorage.getItem(DISMISS_KEY) || '0');
      return ts > 0 && (Date.now() - ts) < DISMISS_TTL_MS;
    } catch (_) {
      return false;
    }
  }

  function markDismissed() {
    try { localStorage.setItem(DISMISS_KEY, String(Date.now())); } catch (_) {}
  }

  function injectStyles() {
    if (document.getElementById('lc-pwa-styles')) return;
    const style = document.createElement('style');
    style.id = 'lc-pwa-styles';
    style.textContent = `
      .lc-install-banner {
        position: fixed;
        left: 16px;
        right: 16px;
        bottom: 16px;
        max-width: 440px;
        margin: 0 auto;
        background: #0f172a;
        color: #f8fafc;
        border: 1px solid #334155;
        border-radius: 14px;
        padding: 12px 14px;
        display: flex;
        align-items: center;
        gap: 12px;
        box-shadow: 0 16px 40px rgba(15, 23, 42, 0.28);
        z-index: 9999;
        font-family: 'Plus Jakarta Sans', system-ui, -apple-system, sans-serif;
        animation: lcSlideUp 260ms cubic-bezier(0.22, 1, 0.36, 1) both;
      }
      @keyframes lcSlideUp {
        from { opacity: 0; transform: translateY(18px); }
        to { opacity: 1; transform: translateY(0); }
      }
      .lc-install-icon {
        width: 40px;
        height: 40px;
        border-radius: 10px;
        flex-shrink: 0;
        display: block;
      }
      .lc-install-copy {
        flex: 1;
        min-width: 0;
      }
      .lc-install-title {
        font-size: 13.5px;
        font-weight: 700;
        color: #ffffff;
        line-height: 1.25;
      }
      .lc-install-sub {
        font-size: 12px;
        color: #cbd5e1;
        line-height: 1.35;
        margin-top: 2px;
      }
      .lc-install-btn {
        border: none;
        border-radius: 8px;
        background: #0284c7;
        color: #ffffff;
        font-family: inherit;
        font-size: 12.5px;
        font-weight: 700;
        padding: 8px 14px;
        cursor: pointer;
        white-space: nowrap;
        flex-shrink: 0;
      }
      .lc-install-btn:hover { background: #0369a1; }
      .lc-install-close {
        border: none;
        background: transparent;
        color: #94a3b8;
        font-size: 18px;
        line-height: 1;
        padding: 4px;
        cursor: pointer;
        flex-shrink: 0;
      }
      .lc-install-close:hover { color: #ffffff; }
    `;
    document.head.appendChild(style);
  }

  function removeBanner() {
    const existing = document.getElementById('lcInstallBanner');
    if (existing) existing.remove();
  }

  function showInstallBanner(mode) {
    if (isStandalone() || isDismissedRecently()) return;
    if (document.getElementById('lcInstallBanner')) return;
    injectStyles();

    const banner = document.createElement('div');
    banner.id = 'lcInstallBanner';
    banner.className = 'lc-install-banner';
    banner.setAttribute('role', 'dialog');
    banner.setAttribute('aria-label', 'Install LoomCare app');

    const subtitle = mode === 'ios'
      ? 'Tap Share, then "Add to Home Screen"'
      : 'Add to your home screen for quick app access';

    banner.innerHTML = `
      <img src="/assets/icon-192.png" alt="LoomCare" class="lc-install-icon" />
      <div class="lc-install-copy">
        <div class="lc-install-title">Install LoomCare</div>
        <div class="lc-install-sub">${subtitle}</div>
      </div>
      ${mode === 'prompt' ? '<button type="button" class="lc-install-btn" id="lcInstallConfirm">Install</button>' : ''}
      <button type="button" class="lc-install-close" id="lcInstallClose" aria-label="Dismiss">&times;</button>
    `;

    document.body.appendChild(banner);

    const closeBtn = document.getElementById('lcInstallClose');
    if (closeBtn) {
      closeBtn.addEventListener('click', () => {
        markDismissed();
        removeBanner();
      });
    }

    const confirmBtn = document.getElementById('lcInstallConfirm');
    if (confirmBtn) {
      confirmBtn.addEventListener('click', async () => {
        if (!deferredPrompt) return;
        deferredPrompt.prompt();
        try {
          const choice = await deferredPrompt.userChoice;
          if (choice && choice.outcome === 'dismissed') markDismissed();
        } catch (_) {}
        deferredPrompt = null;
        removeBanner();
      });
    }
  }

  // Register Service Worker so browsers recognize the site as an installable PWA
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }

  // Android Chrome / Edge / Samsung Internet native install event
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    deferredPrompt = event;
    showInstallBanner('prompt');
  });

  window.addEventListener('appinstalled', () => {
    deferredPrompt = null;
    removeBanner();
  });

  // iOS Safari fallback (does not fire beforeinstallprompt)
  window.addEventListener('load', () => {
    if (isIos() && !isStandalone()) {
      setTimeout(() => showInstallBanner('ios'), 900);
    }
  });
})();

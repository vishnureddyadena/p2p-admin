/* ============================================================
   BROHOOD — main.js
   Handles: Custom Cursor · Theme Toggle · Lucide Icons · Toast
   ============================================================ */

// ── Custom Cursor ──────────────────────────────────────────
const cursor     = document.getElementById('custom-cursor');
const cursorRing = document.getElementById('custom-cursor-ring');

let mouseX = -100, mouseY = -100;
let ringX  = -100, ringY  = -100;

document.addEventListener('mousemove', e => {
  mouseX = e.clientX;
  mouseY = e.clientY;
  if (cursor) {
    cursor.style.left = mouseX + 'px';
    cursor.style.top  = mouseY + 'px';
  }
});

function animateRing() {
  ringX += (mouseX - ringX) * 0.15;
  ringY += (mouseY - ringY) * 0.15;
  if (cursorRing) {
    cursorRing.style.left = ringX + 'px';
    cursorRing.style.top  = ringY + 'px';
  }
  requestAnimationFrame(animateRing);
}
animateRing();

// Cursor hover state for interactive elements
document.querySelectorAll('a, button, [data-cursor-hover]').forEach(el => {
  el.addEventListener('mouseenter', () => cursorRing?.classList.add('hovering'));
  el.addEventListener('mouseleave', () => cursorRing?.classList.remove('hovering'));
});

// ── Theme Toggle ───────────────────────────────────────────
const THEME_KEY = 'brohood_theme';

export function applyTheme(theme) {
  document.body.classList.remove('dark-theme', 'light-theme');
  document.body.classList.add(theme === 'light' ? 'light-theme' : 'dark-theme');
  localStorage.setItem(THEME_KEY, theme);
  updateThemeIcon(theme);
  
  if (typeof window.updateEarnings === 'function') {
    const activeBtn = document.querySelector('#earn-tabs .tab-btn.active');
    if (activeBtn) window.updateEarnings(activeBtn.textContent.toLowerCase());
  }
}

function updateThemeIcon(theme) {
  const icons = document.querySelectorAll('.theme-icon');
  icons.forEach(icon => {
    icon.setAttribute('data-lucide', theme === 'light' ? 'moon' : 'sun');
  });
  if (typeof lucide !== 'undefined') lucide.createIcons();
}

// Apply saved theme on load
const savedTheme = localStorage.getItem(THEME_KEY) || 'dark';
applyTheme(savedTheme);

// Wire all toggle buttons safely without duplication
document.querySelectorAll('.theme-toggle-btn').forEach(btn => {
  // Remove any inline onclick or existing listeners if necessary, or check if we already wired it
  if (!btn.dataset.wired) {
    btn.dataset.wired = "true";
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const current = document.body.classList.contains('light-theme') ? 'light' : 'dark';
      applyTheme(current === 'light' ? 'dark' : 'light');
    });
  }
});

// ── Toast Notification System ──────────────────────────────
const toastContainer = document.getElementById('toast-container');

export function showToast(title, message = '', type = 'info', duration = 3500) {
  if (!toastContainer) return;

  const iconMap = {
    success: 'check-circle',
    error:   'x-circle',
    info:    'info',
    warning: 'alert-triangle',
  };

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.innerHTML = `
    <div class="toast-icon">
      <i data-lucide="${iconMap[type] || 'info'}" style="width:18px;height:18px;"></i>
    </div>
    <div class="toast-body">
      <div class="toast-title">${title}</div>
      ${message ? `<div class="toast-msg">${message}</div>` : ''}
    </div>
  `;

  toastContainer.appendChild(toast);
  if (typeof lucide !== 'undefined') lucide.createIcons();

  const dismiss = () => {
    toast.classList.add('dismissing');
    toast.addEventListener('animationend', () => toast.remove(), { once: true });
  };

  setTimeout(dismiss, duration);
  toast.addEventListener('click', dismiss);
}

// ── Lucide Icons Init ──────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  if (typeof lucide !== 'undefined') lucide.createIcons();
});

// ── Count-Up Animation ─────────────────────────────────────
export function countUp(element, target, duration = 1500, prefix = '', suffix = '') {
  let start = 0;
  const startTime = performance.now();
  const isFloat = target % 1 !== 0;

  function update(currentTime) {
    const elapsed  = currentTime - startTime;
    const progress = Math.min(elapsed / duration, 1);
    const eased    = 1 - Math.pow(1 - progress, 3);
    const current  = start + (target - start) * eased;
    element.textContent = prefix + (isFloat ? current.toFixed(2) : Math.floor(current)) + suffix;
    if (progress < 1) requestAnimationFrame(update);
  }
  requestAnimationFrame(update);
}

// ── Re-export showToast globally ──────────────────────────
window.showToast = showToast;
window.countUp   = countUp;

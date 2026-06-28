/* main.js — Dental Sonrisa */

// Auto-dismiss flash messages after 5 seconds
document.addEventListener('DOMContentLoaded', () => {
  const flashes = document.querySelectorAll('.flash');
  flashes.forEach(f => {
    setTimeout(() => {
      f.style.opacity = '0';
      f.style.transform = 'translateY(-8px)';
      f.style.transition = 'all 0.4s ease';
      setTimeout(() => f.remove(), 400);
    }, 5000);
  });

  // Toggle password visibility
  const toggleBtn = document.getElementById('toggle-pw');
  const pwInput = document.getElementById('password');
  if (toggleBtn && pwInput) {
    toggleBtn.addEventListener('click', () => {
      const isText = pwInput.type === 'text';
      pwInput.type = isText ? 'password' : 'text';
      toggleBtn.textContent = isText ? '👁' : '🙈';
    });
  }

  // Login button loading state
  const loginForm = document.getElementById('login-form');
  const loginBtn = document.getElementById('login-btn');
  if (loginForm && loginBtn) {
    loginForm.addEventListener('submit', () => {
      loginBtn.textContent = 'Ingresando…';
      loginBtn.disabled = true;
    });
  }
});

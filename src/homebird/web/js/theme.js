// Runs before first paint (classic script, no module deferral) so the saved theme never flashes.
try {
  const theme = localStorage.getItem("hb-theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch (_) { /* storage blocked: follow the system */ }

// Appliqué avant l'affichage, pour éviter un flash du mauvais thème.
try { var t = localStorage.getItem("potarr.theme"); if (t) document.documentElement.dataset.theme = t; } catch (e) { /* stockage indisponible */ }

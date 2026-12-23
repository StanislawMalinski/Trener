// Opis wybranego stopnia skali pod pytaniem.
document.querySelectorAll(".skala").forEach((pole) => {
  const opis = pole.querySelector("output");
  const pokaz = () => {
    const w = pole.querySelector("input:checked");
    if (w) opis.textContent = w.dataset.opis;
  };
  pole.addEventListener("change", pokaz);
  pokaz();
});
// Usuwanie wymaga drugiego kliknięcia.
document.querySelectorAll("[data-pewne]").forEach((b) => {
  const tekst = b.textContent;
  b.addEventListener("click", (e) => {
    if (b.dataset.gotowe) return;
    e.preventDefault();
    b.dataset.gotowe = "1";
    b.textContent = b.dataset.pewne;
    setTimeout(() => { delete b.dataset.gotowe; b.textContent = tekst; }, 4000);
  });
});

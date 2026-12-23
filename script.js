// =========================================
// Campo do WhatsApp com bandeira e código do país
// Docs: https://intl-tel-input.com/docs/vanilla-javascript
// =========================================
const phoneInput = document.querySelector("#whatsapp");

const phone = window.intlTelInput(phoneInput, {
  initialCountry: "us", // país que já vem selecionado
  separateDialCode: true, // mostra o +1, +55... ao lado da bandeira
  strictMode: true, // só deixa digitar números
  // Ao enviar, cria campos escondidos com o número completo (+5521...) e o país
  hiddenInputs: () => ({ phone: "whatsapp_full", country: "whatsapp_country" }),
  // Arquivo que sabe validar e formatar números de cada país
  loadUtils: () => import("https://cdn.jsdelivr.net/npm/intl-tel-input@29.5.13/dist/js/utils.js"),
});

// =========================================
// Antes de enviar: o número é válido para o país escolhido?
// =========================================
const form = document.querySelector(".signup-form");

form.addEventListener("submit", (event) => {
  if (phone.isValidNumber() === false) {
    event.preventDefault(); // não envia
    phoneInput.setCustomValidity("Please enter a valid WhatsApp number.");
    phoneInput.reportValidity(); // mostra o aviso no campo
  }
});

// Quando a pessoa volta a digitar, some o aviso
phoneInput.addEventListener("input", () => {
  phoneInput.setCustomValidity("");
});

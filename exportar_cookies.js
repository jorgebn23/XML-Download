// Cole este script no Console do DevTools (F12) enquanto estiver
// logado no portal Sefaz Online do Acre (sefazonline.ac.gov.br).
// Ele copia os cookies da sessao autenticada para a area de
// transferencia no formato JSON, pronto para colar na interface
// ou enviar ao endpoint POST /importar-sessao da API.
//
// Usa copy() do DevTools (funciona mesmo sem foco no documento).

(function () {
  var cookies = {};
  document.cookie.split(";").forEach(function (c) {
    var parts = c.trim().split("=");
    var name = decodeURIComponent(parts.shift());
    var value = decodeURIComponent(parts.join("="));
    if (name) {
      cookies[name] = value;
    }
  });

  var payload = JSON.stringify({ cookies: cookies }, null, 2);

  // copy() is a DevTools Console built-in — works even when
  // the document is not focused (unlike navigator.clipboard).
  copy(payload);
  console.log(
    "%c Cookies copiados para a area de transferencia!",
    "color: lime; font-weight: bold; font-size: 14px"
  );
  console.log("Cole no campo da interface web ou no body do POST /importar-sessao:");
  console.log(payload);
})();

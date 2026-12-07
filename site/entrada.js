// Entrada no site: entrar, cadastrar, recuperar a senha e definir uma nova.
// Com a sessão aberta, carrega o perfil e chama iniciar() (app.js).
"use strict";

let appIniciado = false;

function telaEntrada(modo, aviso = "") {
  document.body.classList.add("sem-sessao");
  const titulo = { entrar: "Entrar", cadastrar: "Criar conta", recuperar: "Recuperar senha", "nova-senha": "Nova senha" }[modo];
  const campo = (nome, rotulo, tipo, extra = "") =>
    `<div class="campo"><label for="e-${nome}">${rotulo}</label><input id="e-${nome}" name="${nome}" type="${tipo}" ${extra} required></div>`;
  const discord = modo === "entrar" || modo === "cadastrar"
    ? `<button type="button" class="botao discord" data-discord>
         <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.3 4.4A19.6 19.6 0 0 0 15.4 3l-.6 1.3a18 18 0 0 0-5.6 0L8.6 3a19.5 19.5 0 0 0-4.9 1.4C.6 9 0 13.6.3 18.1a19.7 19.7 0 0 0 6 3l1.3-2.1c-.7-.3-1.4-.6-2-1l.5-.4a14 14 0 0 0 11.8 0l.5.4c-.6.4-1.3.7-2 1l1.3 2.1a19.6 19.6 0 0 0 6-3c.5-5.2-.8-9.7-3.4-13.7zM8.5 15.3c-1.2 0-2.1-1-2.1-2.3s.9-2.3 2.1-2.3 2.2 1 2.1 2.3c0 1.3-.9 2.3-2.1 2.3zm7 0c-1.2 0-2.1-1-2.1-2.3s.9-2.3 2.1-2.3 2.2 1 2.1 2.3c0 1.3-.9 2.3-2.1 2.3z"/></svg>
         ${modo === "entrar" ? "Entrar" : "Criar conta"} com Discord</button>
       <div class="ou"><span>ou com e-mail</span></div>` : "";
  const campos = {
    entrar: campo("email", "E-mail", "email", 'autocomplete="email"') + campo("senha", "Senha", "password", 'autocomplete="current-password"'),
    cadastrar: campo("apelido", "Apelido", "text", 'maxlength="40" autocomplete="nickname"') +
      campo("email", "E-mail", "email", 'autocomplete="email"') +
      campo("senha", "Senha (mínimo 8 caracteres)", "password", 'minlength="8" autocomplete="new-password"'),
    recuperar: campo("email", "E-mail da conta", "email", 'autocomplete="email"'),
    "nova-senha": campo("senha", "Nova senha (mínimo 8 caracteres)", "password", 'minlength="8" autocomplete="new-password"'),
  }[modo];
  const botao = { entrar: "Entrar", cadastrar: "Criar conta", recuperar: "Enviar link", "nova-senha": "Salvar senha" }[modo];
  const links = {
    entrar: `<a href="#" data-modo="recuperar">Esqueci a senha</a><a href="#" data-modo="cadastrar">Criar uma conta</a>`,
    cadastrar: `<a href="#" data-modo="entrar">Já tenho conta</a>`,
    recuperar: `<a href="#" data-modo="entrar">Voltar</a>`,
    "nova-senha": "",
  }[modo];
  document.getElementById("pagina").innerHTML = `
    <div class="entrada">
      <div class="marca"><div class="logo">OW</div><b>OW <span>TRACKER</span></b></div>
      <section class="painel cartao-entrada">
        <h1>${titulo}</h1>
        ${modo === "cadastrar" ? `<p class="explica">Suas partidas de Overwatch registradas sozinhas, com winrate por herói, mapa e modo.</p>` : ""}
        ${modo === "recuperar" ? `<p class="explica">Enviamos um link para você criar uma senha nova.</p>` : ""}
        ${discord}
        <form id="form-entrada" data-modo="${modo}" novalidate>${campos}
          <div class="aviso-entrada ${aviso ? "visivel" : ""}" id="aviso-entrada">${aviso}</div>
          <button class="botao principal largo" type="submit">${botao}</button>
        </form>
        <div class="links-entrada">${links}</div>
      </section>
      <small class="rodape-entrada">Projeto de fã, sem ligação com a Blizzard Entertainment.</small>
    </div>`;
  document.querySelector("#form-entrada input")?.focus();
}

function avisar(texto, tipo = "erro") {
  const caixa = document.getElementById("aviso-entrada");
  caixa.className = `aviso-entrada visivel ${tipo}`;
  caixa.textContent = texto;
}

document.addEventListener("click", async (e) => {
  const link = e.target.closest("[data-modo]");
  if (link && link.tagName === "A") { e.preventDefault(); return telaEntrada(link.dataset.modo); }
  if (e.target.closest("[data-discord]")) {
    try { await conta.entrarComDiscord(); } catch (erro) { avisar(erro.message); }
  }
});

document.addEventListener("submit", async (e) => {
  if (e.target.id !== "form-entrada") return;
  e.preventDefault();
  const form = e.target, modo = form.dataset.modo;
  const v = Object.fromEntries(new FormData(form).entries());
  const botao = form.querySelector("button[type=submit]");
  if (v.email !== undefined && !/^\S+@\S+\.\S+$/.test(v.email)) return avisar("Digite um e-mail válido.");
  if (v.senha !== undefined && modo !== "entrar" && v.senha.length < 8) return avisar("A senha precisa ter pelo menos 8 caracteres.");
  if (v.senha !== undefined && !v.senha) return avisar("Digite a senha.");
  botao.disabled = true;
  try {
    if (modo === "entrar") {
      await conta.entrar(v.email.trim(), v.senha);  // onAuthStateChange abre o app
    } else if (modo === "cadastrar") {
      const r = await conta.cadastrar(v.apelido.trim(), v.email.trim(), v.senha);
      if (r.confirmar) telaEntrada("entrar", `Quase lá! Enviamos um link de confirmação para <b>${esc(v.email.trim())}</b>. Confirme e depois entre aqui.`);
    } else if (modo === "recuperar") {
      await conta.recuperar(v.email.trim());
      avisar("Se existir uma conta com esse e-mail, o link chega em instantes.", "ok");
    } else if (modo === "nova-senha") {
      await conta.trocarSenha(v.senha);
      history.replaceState(null, "", location.pathname + "#/dashboard");
      await abrirApp();
      mostrarToast("Senha nova salva.");
    }
  } catch (erro) {
    avisar(erro.message);
  } finally {
    if (document.body.contains(botao)) botao.disabled = false;
  }
});

async function abrirApp() {
  if (appIniciado) return;
  appIniciado = true;
  document.body.classList.remove("sem-sessao");
  document.getElementById("pagina").innerHTML = `<div class="vazio">Carregando…</div>`;
  try {
    const usuario = await conta.perfil();
    await iniciar(usuario);
  } catch (erro) {
    appIniciado = false;
    telaEntrada("entrar", esc(erro.message));
  }
}

// Volta de um link de recuperação de senha (?nova-senha=1).
const pedeNovaSenha = new URLSearchParams(location.search).has("nova-senha");

conta.aoMudar((evento, sessao) => {
  // Sem await aqui dentro (recomendação do supabase-js): agenda o trabalho.
  setTimeout(() => {
    if (evento === "PASSWORD_RECOVERY" || (sessao && pedeNovaSenha && !appIniciado)) return telaEntrada("nova-senha");
    if (evento === "SIGNED_OUT") { appIniciado = false; app.partidas = []; desconectarAoVivo(); return telaEntrada("entrar"); }
    if (sessao && (evento === "INITIAL_SESSION" || evento === "SIGNED_IN")) return abrirApp();
    if (!sessao && evento === "INITIAL_SESSION") {
      const erro = new URLSearchParams(location.search).get("error_description");
      if (erro) history.replaceState(null, "", location.pathname);
      return telaEntrada("entrar", erro ? esc(erro) : "");
    }
  }, 0);
});

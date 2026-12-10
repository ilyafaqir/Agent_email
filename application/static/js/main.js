// Utilitaires JavaScript vanilla (sans framework externe)

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

// Menu latéral mobile
document.addEventListener("DOMContentLoaded", function () {
  const toggleBtn = document.getElementById("sidebarToggle");
  const sidebar = document.getElementById("appSidebar");
  if (toggleBtn && sidebar) {
    toggleBtn.addEventListener("click", function () {
      sidebar.classList.toggle("show");
    });
  }

  // Bouton de test de connexion Gmail dans le formulaire d'ajout / profil client
  document.querySelectorAll("[data-test-gmail]").forEach(function (btn) {
    btn.addEventListener("click", async function () {
      const form = btn.closest("form");
      if (!form) return;

      const gmailInput = form.querySelector('input[name="gmail_address"]');
      const pwdInput = form.querySelector('input[name="app_password"]');
      const clientId = btn.getAttribute("data-client-id") || "";
      const resultBox = form.querySelector(".gmail-test-result");

      const payload = {
        gmail_address: gmailInput ? gmailInput.value.trim() : "",
        app_password: pwdInput ? pwdInput.value.trim() : "",
        client_id: clientId ? parseInt(clientId, 10) : null,
      };

      const originalText = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Test en cours...";
      if (resultBox) {
        resultBox.className = "gmail-test-result mt-2 small text-muted";
        resultBox.textContent = "Connexion à smtp.gmail.com:587...";
      }

      try {
        const resp = await fetch("/clients/test-gmail", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify(payload),
        });
        const data = await resp.json();
        if (resultBox) {
          resultBox.className =
            "gmail-test-result mt-2 alert py-2 px-3 small " +
            (data.ok ? "alert-success" : "alert-danger");
          resultBox.textContent = data.message || "Résultat inconnu.";
        }
      } catch (err) {
        if (resultBox) {
          resultBox.className = "gmail-test-result mt-2 alert alert-danger py-2 px-3 small";
          resultBox.textContent = "Erreur réseau lors du test SMTP.";
        }
      } finally {
        btn.disabled = false;
        btn.textContent = originalText;
      }
    });
  });

  // Insertion rapide de variables dynamiques dans les modèles d'emails
  document.querySelectorAll("[data-insert-var]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const variable = btn.getAttribute("data-insert-var");
      const targetId = btn.getAttribute("data-target-input");
      const field = document.getElementById(targetId);
      if (!field) return;

      const start = field.selectionStart || field.value.length;
      const end = field.selectionEnd || field.value.length;
      field.value =
        field.value.substring(0, start) + variable + field.value.substring(end);
      field.focus();
      field.selectionStart = field.selectionEnd = start + variable.length;
      field.dispatchEvent(new Event("input"));
    });
  });
});

// Fonction utilitaire de remplacement des variables pour la prévisualisation client-side
function renderEmailVariables(text, ctx) {
  if (!text) return "";
  return text
    .replaceAll("{{client_name}}", ctx.client_name || "")
    .replaceAll("{{company_name}}", ctx.company_name || "")
    .replaceAll("{{recruiter_name}}", ctx.recruiter_name || "")
    .replaceAll("{{job_title}}", ctx.job_title || "")
    .replaceAll("{{recipient_email}}", ctx.recipient_email || "");
}

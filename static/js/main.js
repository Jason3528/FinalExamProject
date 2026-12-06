document.addEventListener("submit", (event) => {
  const message = event.target.dataset && event.target.dataset.confirm;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

const form = document.getElementById("job-form");

if (form) {
  const rules = {
    customer_name: (v) => (v.trim() ? "" : "Enter the customer's name."),
    phone: (v) =>
      !v.trim() || v.replace(/\D/g, "").length >= 10
        ? ""
        : "Enter a phone number with at least 10 digits.",
    email: (v) =>
      !v.trim() || /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.trim())
        ? ""
        : "Enter a valid email address.",
    address: (v) => (v.trim() ? "" : "Enter the job address."),
    lawn_sqft: (v) => {
      const n = Number(v);
      return v !== "" && n >= 500 && n <= 200000
        ? ""
        : "Enter the lawn size in square feet (500 to 200,000).";
    },
    scheduled_date: (v) => {
      if (!v) return "Pick a valid date.";
      const today = new Date().toISOString().slice(0, 10);
      return v >= today ? "" : "Pick today or a future date.";
    },
  };

  function showError(name, message) {
    const span = form.querySelector(`.field-error[data-for="${name}"]`);
    const input = form.elements[name];
    if (span) span.textContent = message;
    if (input && input.classList) input.classList.toggle("invalid", Boolean(message));
  }

  form.addEventListener("submit", (event) => {
    let valid = true;
    for (const [name, check] of Object.entries(rules)) {
      const message = check(form.elements[name].value);
      showError(name, message);
      if (message) valid = false;
    }
    if (!valid) {
      event.preventDefault();
      const firstBad = form.querySelector(".invalid");
      if (firstBad) firstBad.focus();
    }
  });

  for (const name of Object.keys(rules)) {
    form.elements[name].addEventListener("blur", (event) => {
      showError(name, rules[name](event.target.value));
    });
  }

  const quoteEmpty = document.getElementById("quote-empty");
  const quoteLines = document.getElementById("quote-lines");
  const quoteTotal = document.getElementById("quote-total");
  const quoteTime = document.getElementById("quote-time");
  let timer = null;

  function money(n) {
    const sign = n < 0 ? "-" : "";
    return `${sign}$${Math.abs(n).toFixed(2)}`;
  }

  function clearQuote() {
    quoteLines.replaceChildren();
    quoteTotal.textContent = "";
    quoteTime.textContent = "";
    quoteEmpty.hidden = false;
  }

  async function updateQuote() {
    try {
      const response = await fetch("/quote", { method: "POST", body: new FormData(form) });
      if (!response.ok) {
        clearQuote();
        return;
      }
      const data = await response.json();
      quoteEmpty.hidden = true;
      quoteLines.replaceChildren();
      for (const line of data.lines) {
        const li = document.createElement("li");
        const label = document.createElement("span");
        const amount = document.createElement("span");
        label.textContent = line.label;
        amount.textContent = money(line.amount);
        li.append(label, amount);
        quoteLines.append(li);
      }
      quoteTotal.textContent = `Total ${money(data.price)}`;
      quoteTime.textContent = `About ${data.minutes} minutes on site`;
    } catch (err) {
      clearQuote();
    }
  }

  form.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(updateQuote, 300);
  });

  if (form.elements.lawn_sqft.value) updateQuote();
}

const draftButtons = document.querySelectorAll(".draft-message");

if (draftButtons.length) {
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  const panel = document.getElementById("message-panel");
  const title = document.getElementById("message-title");
  const errorBox = document.getElementById("message-error");
  const textBox = document.getElementById("message-text");
  const copyButton = document.getElementById("message-copy");

  function showPanel(customer, message, error) {
    title.textContent = `Text for ${customer}`;
    errorBox.textContent = error || "";
    errorBox.hidden = !error;
    textBox.value = message || "";
    textBox.hidden = Boolean(error);
    copyButton.hidden = Boolean(error);
    panel.hidden = false;
    panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  for (const button of draftButtons) {
    button.addEventListener("click", async () => {
      const label = button.textContent;
      button.disabled = true;
      button.textContent = "Writing...";
      try {
        const response = await fetch(button.dataset.url, {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
        });
        let data = {};
        try {
          data = await response.json();
        } catch (err) {
          data = { error: "Something went wrong drafting the message. Refresh and try again." };
        }
        showPanel(button.dataset.customer, data.message, data.error);
      } catch (err) {
        showPanel(button.dataset.customer, "", "Could not reach the server. Check your connection.");
      } finally {
        button.disabled = false;
        button.textContent = label;
      }
    });
  }

  copyButton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(textBox.value);
      copyButton.textContent = "Copied";
    } catch (err) {
      textBox.select();
      copyButton.textContent = "Press Ctrl+C";
    }
    setTimeout(() => (copyButton.textContent = "Copy"), 1500);
  });

  document.getElementById("message-close").addEventListener("click", () => {
    panel.hidden = true;
  });
}

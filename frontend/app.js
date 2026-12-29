(function () {
  const cfg = window.APP_CONFIG || {};
  const statusEl = document.getElementById("status");
  const show = (s) => { statusEl.textContent = s; };

  async function poll(jobId, token) {
    for (;;) {
      const r = await fetch(`${cfg.apiBase}/jobs/${jobId}`, { headers: { Authorization: `Bearer ${token}` } });
      const j = await r.json();
      show(`Job ${j.id}\nstatus: ${j.status}\nattempts: ${j.attempts}` + (j.result_url ? `\nresult: ${j.result_url}` : ""));
      if (j.status === "succeeded" || j.status === "failed") return;
      await new Promise((res) => setTimeout(res, 3000));
    }
  }

  document.getElementById("go").addEventListener("click", async () => {
    const token = document.getElementById("token").value.trim();
    const prompt = document.getElementById("prompt").value;
    show("Submitting…");
    try {
      const r = await fetch(`${cfg.apiBase}/generate`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify({ prompt }),
      });
      const j = await r.json();
      if (!r.ok) { show(`Error ${r.status}: ${j.detail || JSON.stringify(j)}`); return; }
      poll(j.id, token);
    } catch (e) {
      show(`Could not reach the API (${cfg.apiBase}): ${e}`);
    }
  });
})();

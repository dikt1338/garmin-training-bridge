"use strict";
// Keep the current form visible while the Garmin request is running. No invented percentages.
document.addEventListener("submit", function (event) {
  const form = event.target;
  const action = form.getAttribute("action") || "";
  const messages = {
    export: "Trainingsdaten werden von Garmin abgerufen. Bitte warten …",
    calendar_export: "Kalender wird abgerufen. Bitte warten …",
    preview: "Datei und Kalender werden geprüft …",
    commit: "Trainings werden übertragen. Bitte nicht erneut absenden …",
    change_commit: "Kalender wird geändert. Bitte nicht erneut absenden …"
  };
  if (!messages[action]) return;
  if (form.dataset.busy) { event.preventDefault(); return; }
  form.dataset.busy = "yes";
  const progress = document.getElementById("progress");
  if (progress) {
    progress.hidden = false;
    progress.querySelector("span").textContent = messages[action];
  }
});
window.addEventListener("pageshow", () => {
  document.querySelectorAll("form[data-busy]").forEach(f => delete f.dataset.busy);
  const progress = document.getElementById("progress");
  if (progress) progress.hidden = true;
});
// Only use the native share sheet with a real File, and only on a fresh user gesture.
// The ordinary same-origin GET attachment always remains available.
for (const link of document.querySelectorAll("a[data-file-download]")) {
  const button = document.getElementById("share-file");
  const hint = document.getElementById("share-hint");
  if (!button || !navigator.share || !navigator.canShare || typeof File === "undefined") continue;
  fetch(link.href, {credentials: "same-origin", cache: "no-store", redirect: "error"})
    .then(async response => {
      if (!response.ok || !response.headers.get("content-disposition") ||
          !response.headers.get("content-type")?.includes("application/octet-stream")) throw Error("download");
      const file = new File([await response.blob()], link.download, {type:"application/json"});
      if (!navigator.canShare({files:[file]})) return;
      button.hidden = false;
      button.addEventListener("click", async () => {
        try { await navigator.share({files:[file]}); }
        catch (error) {
          if (error.name !== "AbortError") hint.textContent = "Teilen nicht möglich. Bitte Datei herunterladen.";
        }
      });
    }).catch(() => { /* Direct GET link remains available. */ });
}

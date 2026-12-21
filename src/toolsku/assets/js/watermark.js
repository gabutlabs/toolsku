import { loadLogo, loadSource, updatePreview } from "./watermark-preview.js";

const byId = id => document.getElementById(id);
const form = byId("editor");
const fields = form.elements;
const source = byId("source");
const zone = byId("zone");
const progress = byId("progress");
const download = byId("download");
const apply = byId("apply");
let expiry;

function selectSource() {
    const file = source.files[0];
    const valid = file && file.size > 0 && file.size <= 20000000 && /\.(pdf|jpe?g|png|webp)$/i.test(file.name);
    const pdf = valid && /\.pdf$/i.test(file.name);
    byId("file-error").textContent = file && !valid ? "Choose a nonempty PDF, JPG, PNG or WebP up to 20 MB." : "";
    byId("filename").textContent = valid ? file.name : "Drop a PDF or image here";
    byId("choose").textContent = valid ? "Change file" : "Choose file";
    byId("workspace").hidden = byId("controls").hidden = !valid;
    byId("page-options").hidden = !pdf;
    byId("scope").value = "all";
    fields.pages.value = "";
    loadSource(valid ? file : null, pdf);
}

function sync() {
    clearTimeout(expiry);
    progress.textContent = "";
    download.hidden = true;
    download.removeAttribute("href");
    apply.hidden = false;
    const logo = fields.kind.value === "logo";
    byId("text-fields").hidden = fields.text.disabled = fields.color.disabled = logo;
    byId("logo-field").hidden = fields.logo.disabled = !logo;
    byId("positions").disabled = byId("positions").hidden = fields.repeat.checked;
    const location = fields.position.value.replace("-", " ");
    byId("location").textContent = location[0].toUpperCase() + location.slice(1);
    byId("ranges").hidden = fields.pages.disabled = byId("scope").value === "all";
    for (const range of form.querySelectorAll("[type=range]")) {
        const value = range.nextElementSibling;
        value.textContent = range.value + value.dataset.unit;
        range.setAttribute("aria-valuetext", value.textContent);
    }
    updatePreview();
}

form.addEventListener("input", event => {
    if (event.target === source) selectSource();
    if (event.target === fields.logo) {
        const file = fields.logo.files[0];
        const valid = file && file.size && file.size <= 5000000 && /\.(jpe?g|png|webp)$/i.test(file.name);
        fields.logo.setCustomValidity(valid ? "" : "Choose a JPG, PNG or WebP up to 5 MB.");
        loadLogo(valid ? file : null);
        if (!valid) fields.logo.reportValidity();
    }
    sync();
});

zone.ondragover = event => {
    event.preventDefault();
    zone.classList.add("is-dragging");
};
zone.ondragleave = () => zone.classList.remove("is-dragging");
zone.ondrop = event => {
    event.preventDefault();
    zone.classList.remove("is-dragging");
    if (byId("inputs").disabled) return;
    if (event.dataTransfer.files.length !== 1) {
        byId("file-error").textContent = "Drop one file at a time.";
        return;
    }
    source.files = event.dataTransfer.files;
    selectSource();
    sync();
};

async function request(url, options) {
    const response = await fetch(url, { ...options, signal: AbortSignal.timeout(90000) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail);
    return data;
}

form.onsubmit = async event => {
    event.preventDefault();
    if (apply.disabled || apply.hidden || byId("workspace").hidden) return;
    const body = new FormData(form);
    byId("inputs").disabled = apply.disabled = true;
    progress.classList.remove("problem");
    progress.textContent = "Uploading your files…";
    try {
        let job = await request(form.action, { method: "POST", body });
        const url = form.action + "/" + job.id;
        while (job.status === "queued" || job.status === "processing") {
            progress.textContent = job.message;
            await new Promise(resolve => setTimeout(resolve, 1000));
            job = await request(url);
        }
        if (job.status !== "completed") throw new Error(job.message);
        download.href = url + "/download";
        download.hidden = false;
        apply.hidden = true;
        progress.textContent = "Your file is ready. Download it within 15 minutes.";
        download.focus({ preventScroll: true });
        expiry = setTimeout(() => {
            sync();
            progress.textContent = "The download expired. Apply the watermark again to create a new copy.";
        }, 900000);
    } catch (error) {
        progress.classList.add("problem");
        progress.textContent = error instanceof TypeError || error instanceof SyntaxError || error instanceof DOMException
            ? "Could not reach the server. Check your connection and try again." : error.message;
    } finally {
        byId("inputs").disabled = apply.disabled = false;
    }
};

selectSource();
sync();

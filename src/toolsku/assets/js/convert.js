const byId = id => document.getElementById(id);
const form = byId("editor");
const source = byId("source");
const problem = byId("problem");
const status = byId("status");
const pages = byId("pages");
const convert = byId("convert");
const download = byId("download");
const order = byId("order");
const thumbs = byId("thumbs");

let items = [];
let generation = 0;
let request, timer, dragging;
let pdfTask, pdf, rendering;
const pdfPanel = byId("pdf");
let first = 1;
let selected = new Set();
let previews = Promise.resolve();

function clear() {
    generation++;
    clearTimeout(timer);
    request?.abort();
    rendering?.cancel();
    pdfTask?.destroy().catch(() => {});
    pdfTask = pdf = dragging = null;
    first = 1;
    items = [];
    form.reset();
    byId("inputs").disabled = false;
    for (const id of ["images", "pdf"]) byId(id).hidden = byId(id).disabled = true;
    byId("actions").hidden = byId("pager").hidden = download.hidden = true;
    download.removeAttribute("href");
    convert.hidden = convert.disabled = false;
    order.replaceChildren();
    thumbs.replaceChildren();
    byId("title").textContent = "Drop one PDF or up to 30 images here";
    byId("size").textContent = "PDF, JPG, PNG or WebP · 50 MB total";
    byId("choose").textContent = "Choose files";
    status.textContent = problem.textContent = "";
    source.focus();
}

function summary() {
    const bytes = items.reduce((sum, item) => sum + item.file.size, 0);
    const count = items.length;
    byId("title").textContent = !pdfPanel.hidden ? items[0].file.name : count + (count === 1 ? " image" : " images");
    byId("size").textContent = (!pdfPanel.hidden ? "1 PDF · " : "") +
        (bytes < 100000 ? Math.ceil(bytes / 1000) + " KB" : (bytes / 1e6).toFixed(2) + " MB");
    byId("choose").textContent = !pdfPanel.hidden ? "Replace PDF" : "Add images";
}

function add(files) {
    if (!files.length || byId("inputs").disabled) return;
    const incoming = files.map(file => ({ file, rotation: 0 }));
    const list = pdfPanel.hidden ? items.concat(incoming) : incoming;
    const isPdf = list.length === 1 && /\.pdf$/i.test(list[0].file.name);
    if (!isPdf && (list.length > 30 || list.some(i => !/\.(jpe?g|png|webp)$/i.test(i.file.name)))) {
        problem.textContent = "Choose one PDF or up to 30 JPG, PNG or WebP images. Clear first to switch types.";
        return;
    }
    if (list.some(i => !i.file.size) || list.reduce((n, i) => n + i.file.size, 0) > 50000000) {
        problem.textContent = "Choose nonempty files totaling up to 50 MB.";
        return;
    }
    if (!pdfPanel.hidden) clear();
    items = list;
    problem.textContent = status.textContent = "";
    byId("actions").hidden = false;
    const panel = byId(isPdf ? "pdf" : "images");
    panel.hidden = panel.disabled = false;
    if (isPdf) {
        openPdf(list[0].file, ++generation);
    } else {
        for (const item of incoming) {
            item.canvas = document.createElement("canvas");
            previews = previews.then(() => previewImage(item));
        }
        displayImages();
    }
}

async function previewImage(item) {
    if (!items.includes(item)) return;
    const url = URL.createObjectURL(item.file);
    try {
        const image = new Image();
        image.src = url;
        await image.decode();
        if (!items.includes(item)) return;
        const scale = 128 / Math.max(image.naturalWidth, image.naturalHeight);
        const canvas = item.canvas;
        canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
        canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
        canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    } catch {
        if (items.includes(item)) problem.textContent = "Image preview unavailable. Remove the file and try another.";
    } finally {
        URL.revokeObjectURL(url);
    }
}

function move(from, to) {
    if (from < 0 || to < 0 || to >= items.length || from === to) return;
    items.splice(to, 0, items.splice(from, 1)[0]);
    displayImages(to);
}

function displayImages(focusIndex) {
    summary();
    order.replaceChildren();
    items.forEach((item, index) => {
        const row = document.createElement("li");
        row.draggable = true;
        row.ondragstart = event => {
            if (byId("inputs").disabled) return event.preventDefault();
            dragging = item;
            event.dataTransfer.setData("text/plain", String(index));
        };
        row.ondragend = () => dragging = null;
        row.ondragover = event => event.preventDefault();
        row.ondrop = event => {
            if (!dragging || byId("inputs").disabled) return;
            event.preventDefault();
            move(items.indexOf(dragging), index);
            dragging = null;
        };
        const name = document.createElement("span");
        name.textContent = (index + 1) + ". " + item.file.name;
        const controls = document.createElement("div");
        controls.className = "row-actions";
        function action(text, label, handler, disabled = false) {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = text;
            button.setAttribute("aria-label", label + " image " + (index + 1));
            button.disabled = disabled;
            button.onclick = handler;
            controls.append(button);
        }
        action("↑", "Move up", () => move(index, index - 1), index === 0);
        action("↓", "Move down", () => move(index, index + 1), index === items.length - 1);
        action("Rotate", "Rotate", () => {
            item.rotation = (item.rotation + 90) % 360;
            item.canvas.style.transform = "rotate(" + item.rotation + "deg)";
            status.textContent = "Image " + (index + 1) + " rotated to " + item.rotation + "°.";
        });
        action("Remove", "Remove", () => {
            items.splice(index, 1);
            if (!items.length) return clear();
            displayImages(Math.min(index, items.length - 1));
        });
        row.append(item.canvas, name, controls);
        order.append(row);
        if (focusIndex === index) controls.querySelector("button:enabled").focus();
    });
}

function syncSelection() {
    const value = pages.value;
    const count = pdf?.numPages;
    problem.textContent = "";
    selected = new Set();
    let error = "";
    if (!value || (value === "all" && count > 100)) error = "Choose 1 to 100 pages, for example 1,3-5.";
    else if (value !== "all") {
        for (const part of value.split(",")) {
            const [start, end = start] = part.split("-").map(Number);
            if (!/^[1-9]\d{0,9}(-[1-9]\d{0,9})?$/.test(part) || end < start || end > count) {
                error = "Enter valid page numbers or ranges in ascending order, like 1,3-5.";
                break;
            }
            if (end - start >= 100) {
                error = "Choose up to 100 pages.";
                break;
            }
            for (let n = start; n <= end; n++) selected.add(n);
            if (selected.size > 100) {
                error = "Choose up to 100 pages.";
                break;
            }
        }
    } else if (count) {
        for (let n = 1; n <= count; n++) selected.add(n);
    }
    if (error) selected.clear();
    convert.disabled = Boolean(error);
    pages.setAttribute("aria-invalid", String(Boolean(error)));
    const hint = byId("selection");
    hint.classList.toggle("invalid", Boolean(error));
    hint.textContent = error || (count ? selected.size + " of " + count + " selected · " +
        (selected.size === 1 ? "Single image" : "ZIP download") : "Select up to 100 pages.");
    for (const button of thumbs.children) {
        button.setAttribute("aria-pressed", String(selected.has(Number(button.value))));
    }
}

function toggle(number) {
    if (!selected.delete(number)) {
        if (selected.size === 100) {
            problem.textContent = "Deselect a page before choosing another.";
            return;
        }
        selected.add(number);
    }
    pages.value = [...selected].sort((a, b) => a - b).join(",");
    syncSelection();
}

async function openPdf(file, version) {
    pdfPanel.disabled = true;
    summary();
    pages.value = "all";
    syncSelection();
    convert.disabled = true;
    status.textContent = "Opening PDF…";
    try {
        const base = "/assets/pdfjs/";
        const library = await import(base + "pdf.min.mjs");
        if (version !== generation) return;
        const data = await file.arrayBuffer();
        if (version !== generation) return;
        library.GlobalWorkerOptions.workerSrc = base + "pdf.worker.min.mjs";
        library.GlobalWorkerOptions.rendererSrc = base + "pdf.renderer.min.mjs";
        const url = new URL(base, location.href);
        pdfTask = library.getDocument({
            data, isEvalSupported: false, maxImageSize: 40000000,
            cMapUrl: url + "cmaps/", standardFontDataUrl: url + "standard_fonts/",
            wasmUrl: url + "wasm/"
        });
        const doc = await pdfTask.promise;
        if (version !== generation) return;
        pdfPanel.disabled = false;
        pdf = doc;
        status.textContent = "";
        showGroup(1);
    } catch (error) {
        if (version !== generation) return;
        status.textContent = "";
        if (error.name === "PasswordException") {
            clear();
            problem.textContent = "Choose a PDF without password protection.";
            return;
        }
        pdfPanel.disabled = false;
        syncSelection();
        problem.textContent = "Preview unavailable. Replace the PDF or enter pages to convert.";
    }
}

function showGroup(start) {
    rendering?.cancel();
    first = start;
    const end = Math.min(first + 7, pdf.numPages);
    byId("pager").hidden = pdf.numPages <= 8;
    byId("prev").disabled = first === 1;
    byId("next").disabled = end === pdf.numPages;
    byId("counter").textContent = first + "–" + end + " of " + pdf.numPages;
    thumbs.replaceChildren();
    for (let n = first; n <= end; n++) {
        const button = document.createElement("button");
        button.type = "button";
        button.value = n;
        button.textContent = "Page " + n;
        button.onclick = () => toggle(n);
        thumbs.append(button);
        previews = previews.then(() => drawPage(button, n));
    }
    syncSelection();
}

async function drawPage(button, n) {
    if (!button.isConnected) return;
    let page;
    try {
        page = await pdf.getPage(n);
        if (!button.isConnected) return;
        const size = page.getViewport({ scale: 1 });
        const viewport = page.getViewport({ scale: 220 / Math.max(size.width, size.height) });
        const canvas = document.createElement("canvas");
        canvas.width = Math.ceil(viewport.width);
        canvas.height = Math.ceil(viewport.height);
        rendering = page.render({ canvasContext: canvas.getContext("2d"), viewport });
        await rendering.promise;
        if (button.isConnected) button.prepend(canvas);
    } catch {
        if (button.isConnected) button.append(" (no preview)");
    } finally {
        rendering = null;
        page?.cleanup();
    }
}

source.onchange = () => {
    const files = [...source.files];
    source.value = "";
    add(files);
};
form.ondragover = event => event.preventDefault();
form.ondrop = event => {
    event.preventDefault();
    add([...event.dataTransfer.files]);
};
byId("clear").onclick = clear;
byId("prev").onclick = () => showGroup(first - 8);
byId("next").onclick = () => showGroup(first + 8);
pages.oninput = syncSelection;
byId("all").onclick = () => { pages.value = "all"; syncSelection(); };
byId("none").onclick = () => { pages.value = ""; syncSelection(); pages.focus(); };

function failed(message) {
    status.textContent = "";
    problem.textContent = message;
    byId("inputs").disabled = false;
    convert.hidden = false;
}

async function poll(url, signal, retries = 0) {
    try {
        const response = await fetch(url, { signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]) });
        if (signal.aborted) return;
        if (response.status === 404) return failed("Conversion expired. Choose Convert to start again.");
        if (!response.ok) throw Error();
        const job = await response.json();
        if (signal.aborted) return;
        if (job.status === "failed") return failed(job.message);
        status.textContent = job.message;
        if (job.status === "completed") {
            download.href = url + "/download";
            download.hidden = false;
            download.focus();
            return;
        }
        timer = setTimeout(() => poll(url, signal), 1000);
    } catch {
        if (signal.aborted) return;
        if (retries >= 3) return failed("Could not check the conversion. Check your connection.");
        status.textContent = "Reconnecting…";
        timer = setTimeout(() => poll(url, signal, retries + 1), 2000);
    }
}

form.onsubmit = async event => {
    event.preventDefault();
    if (!items.length || convert.disabled || byId("inputs").disabled) return;
    const body = new FormData(form);
    for (const item of items) body.append("files", item.file);
    if (pdfPanel.hidden) body.append("rotations", JSON.stringify(items.map(item => item.rotation)));
    byId("inputs").disabled = convert.hidden = true;
    problem.textContent = "";
    status.textContent = "Uploading…";
    request = new AbortController();
    const { signal } = request;
    try {
        const response = await fetch(form.action, { method: "POST", body, signal, redirect: "error" });
        const job = await response.json();
        if (signal.aborted) return;
        if (!response.ok) return failed(job.detail);
        status.textContent = job.message;
        timer = setTimeout(() => poll(form.action + "/" + job.id, signal), 600);
    } catch {
        if (!signal.aborted) failed("Upload interrupted. Check your connection and try again.");
    }
};

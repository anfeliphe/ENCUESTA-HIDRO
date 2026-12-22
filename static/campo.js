"use strict";
const $ = s => document.querySelector(s);
const form = $("#form"), steps = [...document.querySelectorAll(".stage")];
let index = 0, locationFix = null, photo = "", watch = null, timer = null, running = false;
let gpsAttempt = 0, photoAttempt = 0, processing = false, sending = false;
let visitId = crypto.randomUUID(), uncertain = null;
const field = key => form.elements.namedItem(key);
for (const select of document.querySelectorAll("[data-answer]")) {
  for (const text of ["Selecciona una respuesta","Sí","No","Sin información"]) {
    select.add(new Option(text, select.options.length ? text : ""));
  }
}
function message(text = "") {
  $("#message").textContent = text;
  $("#message").hidden = !text;
  if (text) $("#message").scrollIntoView({block:"nearest"});
}
function showStep(i) {
  index = i;
  steps.forEach((stage, n) => { stage.hidden = n !== i; });
  document.querySelectorAll(".steps li").forEach((el,n) => {
    if(n === i) el.setAttribute("aria-current","step"); else el.removeAttribute("aria-current");
    el.classList.toggle("past", n < i);
  });
  if (i === 2) $("#summary").textContent = [field("direccion").value, field("barrio").value,
    locationFix ? "Margen GPS: " + locationFix.precision_m.toFixed(1) + " m" : "", photo ? "Foto adjunta" : ""].filter(Boolean).join(" · ");
  window.scrollTo(0,0);
  steps[i].querySelector("h2").focus({preventScroll:true});
  message();
}
function validStep(n) {
  for(const el of steps[n].querySelectorAll("input:not([type=file]),select,textarea")) {
    if(el.required && el.type !== "password" && !el.value.trim()) el.setCustomValidity("Completa este campo.");
    else el.setCustomValidity("");
    if(!el.reportValidity()) return false;
  }
  if(n === 0 && !locationFix) { message("Captura una ubicación con margen de 20 m o menos para continuar."); $("#locate").focus(); return false; }
  if(n === 1 && (!photo || processing)) { message(processing ? "Espera a que termine de procesarse la foto." : "Agrega una foto de la fachada para continuar."); $("#snap").focus(); return false; }
  return true;
}
form.noValidate = true;
form.addEventListener("input", e => { if(e.target.setCustomValidity) e.target.setCustomValidity(""); });
document.querySelectorAll("[data-next]").forEach(b => b.onclick = () => { if (validStep(index)) showStep(index+1); });
document.querySelectorAll("[data-back]").forEach(b => b.onclick = () => showStep(index-1));
field("agua").onchange = () => {
  const enabled = field("agua").value === "Sí";
  $("#hours").hidden = !enabled; field("horas").disabled = !enabled;
  if (!enabled) field("horas").value = "";
};
function stopGPS() {
  ++gpsAttempt;
  if (watch !== null) navigator.geolocation.clearWatch(watch);
  clearTimeout(timer); watch = null; running = false;
  $("#locate").disabled = false; $("#locate").textContent = locationFix ? "Volver a capturar" : "Capturar ubicación";
}
$("#locate").onclick = () => {
  if (running) return;
  locationFix = null; message();
  if(!window.isSecureContext || !navigator.geolocation) {
    $("#gps").textContent = "Abre el enlace HTTPS en el navegador del celular y activa la ubicación."; return;
  }
  running = true; const attempt = ++gpsAttempt; let best = Infinity;
  $("#locate").disabled = true; $("#gps").textContent = "Buscando la ubicación actual…";
  timer = setTimeout(() => {
    stopGPS(); $("#gps").textContent = Number.isFinite(best)
      ? "Mejor margen: " + best.toFixed(1) + " m. Acércate a un espacio abierto frente al predio y vuelve a capturar."
      : "No se recibió una lectura. Verifica la ubicación del celular y vuelve a intentar.";
  },30000);
  watch = navigator.geolocation.watchPosition(p => {
    if(attempt !== gpsAttempt || Math.abs(Date.now() - p.timestamp) > 30000) return;
    const {latitude:lat,longitude:lng,accuracy} = p.coords;
    if (![lat,lng,accuracy].every(Number.isFinite) || accuracy <= 0) return;
    best = Math.min(best,accuracy);
    if(accuracy > 20) {
      $("#gps").textContent = "Mejor margen: " + best.toFixed(1) + " m. Buscando una lectura de 20 m o menos…"; return;
    }
    locationFix = {lat,lng,precision_m:accuracy,captura:new Date(p.timestamp).toISOString()};
    stopGPS();
    $("#gps").textContent = lat.toFixed(6) + ", " + lng.toFixed(6) + " · Margen: " + accuracy.toFixed(1) + " m · " + new Date(p.timestamp).toLocaleTimeString("es-CO");
  }, err => {
    if(attempt !== gpsAttempt) return;
    stopGPS(); $("#gps").textContent = err.code === 1
      ? "El navegador no tiene permiso. Habilita la ubicación precisa para este sitio y vuelve a capturar."
      : "No se pudo obtener la ubicación. Comprueba la señal y vuelve a capturar.";
  }, {enableHighAccuracy:true,maximumAge:0,timeout:30000});
};
window.addEventListener("pagehide", stopGPS);
$("#snap").onclick = () => $("#camera").click();
$("#choose").onclick = () => $("#gallery").click();
async function preparePhoto(input) {
  const file = input.files[0]; if (!file) return;
  const attempt = ++photoAttempt;
  input.value = ""; photo = ""; processing = true; $("#preview").hidden = true;
  $("#photo-status").textContent = "Preparando foto…";
  const url = URL.createObjectURL(file);
  try {
    if(file.size > 28*1024*1024) throw Error("Elige una foto de menos de 28 MB.");
    const img = new Image(); img.src = url; await img.decode();
    const scale = Math.min(1,1400/Math.max(img.width,img.height)), c = document.createElement("canvas");
    c.width = Math.max(1,Math.round(scale*img.width)); c.height = Math.max(1,Math.round(scale*img.height));
    c.getContext("2d").drawImage(img,0,0,c.width,c.height);
    const jpeg = c.toDataURL("image/jpeg",0.80);
    if(jpeg.length > 1599000) throw Error("La foto es demasiado grande. Elige otra imagen.");
    if(attempt !== photoAttempt) return;
    photo = jpeg.split(",")[1]; $("#preview").src = jpeg; $("#preview").hidden = false;
    $("#photo-status").textContent = "Foto lista. Puedes reemplazarla antes de enviar."; message();
  } catch(e) {
    if(attempt === photoAttempt) $("#photo-status").textContent = e.name === "EncodingError" ? "No se pudo leer la imagen. Toma otra foto o usa JPG o PNG." : e.message;
  } finally { URL.revokeObjectURL(url); if(attempt === photoAttempt) processing = false; }
}
for (const id of ["#camera","#gallery"]) $(id).onchange = e => preparePhoto(e.target);
function makeBody() {
  const data = Object.fromEntries(new FormData(form));
  for(const name of ["pisos","horas","habitantes"]) data[name] = data[name] ? Number(data[name]) : null;
  return JSON.stringify({...data,...locationFix,visita:visitId,foto:photo});
}
async function sendVisit(body) {
  sending = true; $("#submit").disabled = true; $("#submit").textContent = "Guardando…"; message();
  steps[2].querySelector("[data-back]").disabled = true;
  const ctl = new AbortController(), timeout = setTimeout(() => ctl.abort(),90000);
  try {
    const resp = await fetch("/api/visitas",{method:"POST",headers:{"Content-Type":"application/json",
      Authorization:"Bearer "+$("#key").value.trim()},body,signal:ctl.signal});
    if(!resp.ok) {
      if(resp.status < 500) uncertain = null;
      const err = await resp.json().catch(()=>({}));
      throw Error(err.detail || "El servicio no pudo confirmar el envío. Vuelve a intentar.");
    }
    const result = await resp.json(); uncertain = null;
    form.hidden = true; $(".steps").hidden = true; $(".intro").hidden = true; $("#done").hidden = false;
    for(const [name,value] of [["Predio",result.predio],["Visita",result.visita],["Recepción",new Date(result.recibida).toLocaleString("es-CO")]]) {
      const dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent=name; dd.textContent=value; $("#receipt").append(dt,dd);
    }
    $("#done h2").focus(); window.scrollTo(0,0);
  } catch(e) {
    message(e instanceof TypeError || e.name === "AbortError" ? "No se pudo confirmar el envío. Conserva esta página abierta y pulsa Reintentar envío." : e.message);
  } finally {
    clearTimeout(timeout); sending = false; $("#submit").disabled = false;
    $("#submit").textContent = uncertain ? "Reintentar envío" : "Guardar visita";
    steps[2].querySelector("[data-back]").disabled = !!uncertain;
    // Preserve the exact request after an ambiguous response.
    steps[2].querySelectorAll("[name]").forEach(el => el.disabled = !!uncertain || (el.name === "horas" && field("agua").value !== "Sí"));
  }
}
form.onsubmit = e => {
  e.preventDefault(); if(sending) return;
  if(index < 2) { if(validStep(index)) showStep(index+1); return; }
  if(uncertain) { sendVisit(uncertain); return; }
  if(!validStep(2)) return;
  if(!locationFix || Date.now()-Date.parse(locationFix.captura)>15*60*1000) {
    locationFix = null; showStep(0); $("#gps").textContent = "La lectura venció. Captura tu ubicación de nuevo."; $("#locate").focus(); return;
  }
  uncertain = makeBody(); sendVisit(uncertain);
};
$("#restart").onclick = () => window.location.reload();

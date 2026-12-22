"use strict";
const $ = s => document.querySelector(s);
const names = {brigada:"Brigada",municipio:"Municipio",barrio:"Barrio",direccion:"Dirección",uso:"Uso",actividad:"Actividad",habitantes:"Habitantes",pisos:"Pisos visibles",material:"Material",estado:"Estado de la fachada",descripcion:"Descripción de la fachada",agua:"Agua de red",horas:"Horas de servicio al día",medidor:"Medidor",tanque:"Tanque de reserva",cajilla:"Cajilla",observaciones:"Observaciones",lat:"Latitud",lng:"Longitud",precision_m:"Margen GPS (m)",captura:"Captura de ubicación"};
let cursor = null, filter = "", token = "", urls = [], queryVersion = 0;
function node(tag, text, kind) {
  const el = document.createElement(tag);
  if(text !== undefined) el.textContent = text;
  if(kind) el.className = kind;
  return el;
}
async function request(path, method = "GET") {
  const res = await fetch(path,{method,headers:{Authorization:"Bearer "+token}});
  if(!res.ok) throw Error((await res.json().catch(()=>({}))).detail || "No se pudo completar la consulta.");
  return res;
}
function resetList() {
  ++queryVersion;
  $("#list").replaceChildren(); urls.forEach(url=>URL.revokeObjectURL(url)); urls = []; cursor = null; $("#more").hidden = true;
}
function card(v) {
  const box = node("details", undefined, "panel visit");
  const title = node("summary",v.predio+" · "+v.respuestas.direccion);
  title.append(node("time",new Date(v.recibida).toLocaleString("es-CO")));
  const dl = node("dl");
  for(const [k,label] of Object.entries(names)) {
    let val = v.respuestas[k];
    if(k === "captura") val = new Date(val).toLocaleString("es-CO");
    dl.append(node("dt",label),node("dd",val === "" || val == null ? "Sin información" : String(val)));
  }
  const actions = node("div",undefined,"row"), status=node("p"); status.setAttribute("role","status");
  const img = node("img",undefined,"photo"); img.hidden = true; img.alt="Fotografía de la fachada de "+v.predio;
  for(const [suffix,label] of [["foto","Ver foto"],["hidro.csv","Descargar CSV para HIDRO"]]) {
    const btn = node("button",label,"secondary");
    btn.onclick = async () => {
      btn.disabled = true; status.textContent = "";
      try {
        const res = await request("/api/visitas/"+v.visita+"/"+suffix);
        const url = URL.createObjectURL(await res.blob());
        if(!box.isConnected) { URL.revokeObjectURL(url); return; }
        if(suffix === "foto") { urls.push(url); img.src=url; img.hidden=false; btn.hidden=true; }
        else {
          const a = node("a"); a.href=url; a.download="HIDRO-"+v.visita+".csv"; a.click();
          setTimeout(()=>URL.revokeObjectURL(url),2000);
        }
      } catch(e) { status.textContent=e.message; } finally { btn.disabled=false; }
    };
    actions.append(btn);
  }
  const remove = node("button", "Eliminar visita", "delete-visit");
  remove.type = "button";
  remove.onclick = async () => {
    const date = new Date(v.recibida).toLocaleString("es-CO");
    const prompt = [
      "¿Eliminar definitivamente esta visita y su foto?",
      v.predio + " · " + v.respuestas.direccion,
      date + " · Brigada " + v.respuestas.brigada,
      "Visita " + v.visita
    ].join("\n");
    if (!window.confirm(prompt)) return;
    remove.disabled = true;
    status.textContent = "Eliminando visita…";
    try {
      await request("/api/visitas/" + v.visita, "DELETE");
      if (!box.isConnected) return;
      if (img.src) URL.revokeObjectURL(img.src);
      box.remove();
      const count = $("#list").children.length;
      $("#status").textContent = "Visita eliminada. Visitas mostradas: " + count;
    } catch (error) {
      status.textContent = error.message;
      remove.disabled = false;
    }
  };
  actions.append(remove);
  box.append(title,dl,actions,status,img); return box;
}
async function list(append) {
  if(!append) resetList();
  const version = queryVersion;
  $("#status").textContent="Consultando…"; $("#search").disabled=true; $("#more").disabled=true;
  const params = new URLSearchParams({predio:filter});
  if(append && cursor) params.set("antes",cursor);
  try {
    const data = await (await request("/api/visitas?"+params)).json();
    if(version !== queryVersion) return;
    data.visitas.forEach(v=>$("#list").append(card(v)));
    cursor=data.siguiente; $("#more").hidden=!cursor;
    $("#status").textContent = $("#list").children.length ? "Visitas mostradas: "+$("#list").children.length : "No hay visitas para esta consulta.";
  } catch(e) { if(version===queryVersion) $("#status").textContent=e.message; }
  finally { if(version===queryVersion) { $("#search").disabled=false; $("#more").disabled=false; } }
}
$("#filter").onsubmit = e => { e.preventDefault(); filter=$("#code").value.trim(); token=$("#key").value.trim(); list(false); };
$("#more").onclick = () => list(true);
$("#key").oninput = () => {token=""; resetList(); $("#status").textContent=""; $("#search").disabled=false;};

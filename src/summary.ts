import { html, nothing } from "lit";
import type { Summary } from "./types";

export function summary(data: Summary | undefined, unit: string, timezone: string, language = "en") {
  if (!data) return nothing;
  const fr = language.startsWith("fr");
  const stamp = (value: number) => new Date(value * 1000).toLocaleString(language,
    {timeZone: timezone, weekday:"short", hour:"2-digit", minute:"2-digit"});
  const amount = (v:number, u:string) => v.toLocaleString(language,{maximumFractionDigits:2})+" "+u;
  const duration=(minutes:number) => minutes<60?amount(minutes,"min"):amount(Math.floor(minutes/60),"h")+(minutes%60?" "+String(minutes%60).padStart(2,"0"):"");
  const items = [
    ["Min",data.minimum == null ? null : amount(data.minimum,unit)],
    ["Max",data.maximum == null ? null : amount(data.maximum,unit)],
    ["Total",data.total == null ? null : data.total_unit==="Wh" && Math.abs(data.total)>=1000 ? amount(data.total/1000,"kWh"):amount(data.total,data.total_unit)],
    [fr?"Pic":"Peak",data.peak == null ? null : stamp(data.peak)],
    [fr?"Durée":"Duration",data.duration == null ? null : duration(data.duration)],
    [fr?"En continu":"Continuous",data.longest == null ? null : duration(data.longest)],
    [fr?"Premier passage":"First crossing",data.crossing == null ? null : stamp(data.crossing)],
  ];
  return html`<section style="margin-top:12px">
    <p style="font-size:12px;color:var(--secondary-text-color);margin:0 0 8px">${stamp(data.start)} – ${stamp(data.end)}</p>
    ${!data.complete?html`<p role="status">${fr?"Période incomplète":"Incomplete window"}</p>`:nothing}
    <div style="display:flex;flex-wrap:wrap;gap:12px 24px;font-variant-numeric:tabular-nums">
    ${items.filter(([,v])=>v!=null).map(([label,v])=>html`<div><small style="display:block;color:var(--secondary-text-color)">${label}</small><strong>${v}</strong></div>`)}
    </div>
    ${data.windows?html`<details style="margin-top:12px"><summary>${fr?"Créneaux compatibles":"Eligible windows"} (${data.windows.length}) ·
      ${data.can_start==null?(fr?"Indéterminé":"Unknown"):data.can_start?(fr?"Démarrage possible":"Can start now"):(fr?"Pas maintenant":"Cannot start now")}</summary>
      ${data.windows.map(w=>html`<p>${stamp(w.start)} – ${stamp(w.end)}</p>`)}
    </details>`:nothing}
  </section>`;
}

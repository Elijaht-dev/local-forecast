import { localize } from "./locale";
import { LitElement, css, html, nothing } from "lit";
import "./search-picker";
import { modelOptions } from "./model-options";
import { controls } from "./styles";
import { entityChoice, entityChoices, initialSettings, type Hass, type Input, type Model, type Named, type Settings } from "./types";

const inputLabels: Record<Input["kind"], string> = {
  history: "Recorded entity", weather: "HA weather forecast", solar: "Forecast.Solar", attribute: "Forecast array attribute",
};

export class ProjectSettings extends LitElement {
  private t(text:string) { return localize(this.hass?.language,text); }
  static properties = {
    project: {}, hass: {}, models: {}, engines: {}, engineId: {}, solarEntries: {},
    busy: {}, saved: {}, quarterHourAvailable: {},
  };
  static styles = [controls, css`
    :host { display: block; }
    form { padding: 16px 18px; }
    fieldset { display: grid; gap: 13px; min-width: 0; padding: 0; margin: 0; border: 0; }
    h2 { margin-bottom: 2px; }
    .pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
    .input { padding: 10px; margin: 10px 0; border: 1px solid var(--lf-border); border-radius: 7px; display: grid; gap: 8px; }
    .head { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
    .small { min-height: 30px; font-size: 12px; }
    details { padding-top: 12px; border-top: 1px solid var(--lf-border); }
    .actions { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; }
    .save { width: 100%; margin-top: 3px; }
  `];

  project: Settings = initialSettings();
  hass?: Hass;
  models: Model[] = [];
  engines: Named[] = [];
  engineId = "";
  solarEntries: Named[] = [];
  busy = false;
  saved = false;
  quarterHourAvailable?: boolean;

  private emit(name: string, detail?: unknown): void {
    this.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true }));
  }

  private updateSetting<K extends keyof Settings>(key: K, value: Settings[K]): void {
    this.emit("project-change", { ...this.project, [key]: value });
  }

  private updateInput(index: number, patch: Partial<Input>): void {
    this.updateSetting("inputs", this.project.inputs.map((item, i) => i === index ? { ...item, ...patch } : item));
  }

  private field(label: string, value: string, change: (value: string) => void, required = false) {
    return html`<label>${this.t(label)}<input .value=${value} ?required=${required}
      @input=${(event: Event) => change((event.target as HTMLInputElement).value)}></label>`;
  }

  private entity(label: string, id: string, kind: "target" | Exclude<Input["kind"], "solar">,
    change: (id: string) => void, required = true) {
    return html`<local-forecast-picker .label=${this.t(label)} .selection=${id ? entityChoice(this.hass, id) : undefined}
      .getChoices=${() => entityChoices(this.hass, kind)} .required=${required} .disabled=${this.busy}
      @selection-change=${(event: CustomEvent<string>) => change(event.detail)}></local-forecast-picker>`;
  }

  private options(label: string, value: string, choices: readonly (readonly [string, string])[], change: (value: string) => void) {
    return html`<label>${this.t(label)}<select .value=${value} @change=${(event: Event) => change((event.target as HTMLSelectElement).value)}>
      ${choices.map(([id, name]) => html`<option value=${id} ?selected=${id === value}>${this.t(name)}</option>`)}
    </select></label>`;
  }

  private count(label: string, key: "horizon_hours" | "history_days" | "refresh_minutes", min: number, max: number) {
    return html`<label>${this.t(label)}<input type="number" min=${min} max=${max} required
      .value=${String(this.project[key])} @change=${(event: Event) =>
        this.updateSetting(key, (event.target as HTMLInputElement).valueAsNumber)}></label>`;
  }

  private inputRow(item: Input, index: number) {
    const patch = (values: Partial<Input>) => this.updateInput(index, values);
    const kindChoices = Object.entries(inputLabels);
    const label = item.kind === "solar" ? "Forecast.Solar entry" : item.kind === "weather" ? this.t("Weather source") : this.t("Entity");
    return html`<section class="input">
      <div class="head"><strong>${this.hass?.language?.startsWith("fr")?"Source":"Input"} ${index + 1}</strong>
        <button type="button" class="small" aria-label=${`Remove input ${index + 1}`}
          @click=${() => this.updateSetting("inputs", this.project.inputs.filter((_, i) => i !== index))}>${this.t("Remove")}</button>
      </div>
      ${this.options("Source", item.kind, kindChoices, (kind) => patch({
        kind: kind as Input["kind"], entity: "", field: kind === "solar" ? "watts" : "temperature",
      }))}
      ${item.kind === "solar" ?
        this.options(label, item.entry_id, [["", "Select an entry"], ...this.solarEntries.map(e => [e.id, e.name] as const)],
          entry_id => patch({ entry_id })) :
        this.entity(label, item.entity, item.kind, entity => patch({ entity }))}
      ${item.kind === "weather" ? this.options(this.t("Forecast field"), item.field, [
        ["temperature", this.t("Temperature")], ["cloud_coverage", this.t("Cloud coverage")], ["humidity", this.t("Humidity")],
        ["precipitation", "Precipitation"], ["precipitation_probability", "Precipitation probability"],
        ["wind_speed", "Wind speed"], ["pressure", "Pressure"], ["uv_index", "UV index"],
      ], field => patch({ field })) : nothing}
      ${item.kind === "solar" ? this.options(this.t("Forecast field"), item.field, [["watts", "Power (W)"], ["wh_period", "Energy (Wh)"]],
        field => patch({ field })) : nothing}
      ${item.kind === "attribute" ? html`
        ${this.field("Array attribute", item.attribute, attribute => patch({ attribute }), true)}
        <div class="pair">
          ${this.field("Timestamp key", item.timestamp_key, timestamp_key => patch({ timestamp_key }), true)}
          ${this.field("Value key", item.value_key, value_key => patch({ value_key }), true)}
        </div>` : nothing}
      ${item.kind !== "history" ? html`
        ${this.entity(this.t("Historical counterpart"), item.history_entity, "history", history_entity => patch({ history_entity }), false)}
        <small>${item.kind === "weather" ? this.t("Uses the recorded weather attribute if empty.") : this.t("Choose a recorded entity in matching units.")}</small>
      ` : nothing}
    </section>`;
  }

  private objectives() {
    const p = this.project;
    const fr = this.hass?.language?.startsWith("fr");
    const a = this.hass?.states[p.target]?.attributes;
    const unit = String(a?.unit_of_measurement ?? "");
    const canTotal = p.solar || p.mode === "interval" || p.mode === "counter" || (p.mode === "auto" && ["total","total_increasing"].includes(String(a?.state_class)))
      || ["W","kW","MW","L/min","L/h","m³/h","gal/min","L/s"].includes(unit);
    const labels: Record<string,string> = fr
      ? {curve:"Courbe",total:"Cumul",minimum:"Minimum",maximum:"Maximum",peak:"Heure du pic",crossing:"Franchissement",duration:"Durée"}
      : {curve:"Curve",total:"Total",minimum:"Minimum",maximum:"Maximum",peak:"Peak time",crossing:"Threshold crossing",duration:"Duration"};
    const choices=Object.entries(labels).filter(([id])=>id!=="total" || canTotal);
    const patch=(data:Partial<Settings>)=>this.emit("project-change",{...p,...data});
    const event=Object.keys(p.weights).some(key=>key==="crossing"||key==="duration");
    const setWeights=(weights:Settings["weights"])=>{
      const tolerances=Object.fromEntries(Object.keys(weights).map(k=>[k,p.tolerances[k]??1]));
      const threshold=weights.crossing||weights.duration?p.threshold??0:p.threshold;
      patch({weights,tolerances,threshold});
    };
    return html`
      <label class="check"><input type="checkbox" .checked=${p.expert} @change=${()=>patch(p.expert?
        {expert:false,weights:{[Object.keys(p.weights)[0]??"curve"]:1},tolerances:{},model:"auto"}:{expert:true})}>
        ${fr?"Mode expert":"Expert mode"}</label>
      ${!p.expert?this.options(fr?"Objectif principal":"Main objective",Object.keys(p.weights)[0],choices,k=>setWeights({[k]:1})):
       html`<section class="input"><strong>${fr?"Objectifs · poids / tolérance":"Objectives · weight / tolerance"}</strong>
       ${choices.map(([key,label])=>html`<label class="check">
         <input type="checkbox" .checked=${!!p.weights[key]} @change=${()=>{
           const weights={...p.weights};
           if (weights[key]) delete weights[key]; else weights[key]=1;
           if(Object.keys(weights).length) setWeights(weights); else this.requestUpdate();
         }}>${this.t(label)}</label>
         ${p.weights[key]?html`<div class="pair">${(["weights","tolerances"] as const).map(field=>html`
            <input type="number" step="any" min="0.000001" aria-label=${label+" "+field}
              .value=${String(p[field][key]??1)} @change=${(e:Event)=>patch({[field]:{...p[field],[key]:(e.target as HTMLInputElement).valueAsNumber}})}>
          `)}</div>`:nothing}`)}
          <small>${fr?"Tolérance dans l’unité prévue ou en minutes pour les horaires et les durées.":"Tolerance in forecast units, or minutes for times and durations."}</small>
       </section>`}
      ${this.options(fr?"Période":"Evaluation window",p.window,[["horizon",fr?"Horizon complet":"Full horizon"],["tomorrow",fr?"Demain":this.t("Tomorrow")]],
        value=>patch({window:value as Settings["window"]}))}
      <label class="check"><input type="checkbox" .checked=${p.threshold!==null} ?disabled=${event}
        @change=${()=>patch({threshold:p.threshold===null?0:null})}>${fr?"Créneaux et seuil":"Threshold windows"}</label>
      ${p.threshold===null?nothing:html`<div class="pair">
        ${this.options(fr?"Condition":"Condition",p.direction,[["above","≥"],["below","≤"]],v=>patch({direction:v as Settings["direction"]}))}
        <label>${fr?"Seuil":"Threshold"} (${p.solar?(/Wh$/.test(unit)?"Wh":"W"):unit})<input type="number" step="any" required .value=${String(p.threshold)}
         @change=${(e:Event)=>patch({threshold:(e.target as HTMLInputElement).valueAsNumber})}></label>
        <label>${fr?"Durée min.":"Minimum"} (min)<input type="number" .step=${String(p.step_minutes)} .min=${String(p.step_minutes)}
         .value=${String(p.minutes)} @change=${(e:Event)=>patch({minutes:(e.target as HTMLInputElement).valueAsNumber})}></label>
      </div>`}
      <label class="check"><input type="checkbox" .checked=${p.strict} @change=${()=>patch({strict:!p.strict})}>
        ${fr?"Mode strict · suspendre les prévisions dégradées":"Strict · suspend degraded forecasts"}</label>
    `;
  }

  private suggestions() {
    const p=this.project;
    if (!p.target || !this.hass || p.inputs.length>=8) return nothing;
    const fr=this.hass.language?.startsWith("fr");
    const excluded=new Set([p.target,...p.inputs.map(i=>i.entity)]);
    const options=Object.entries(this.hass.states).filter(([id,s])=>!excluded.has(id) && s.attributes.forecast_status===undefined &&
      (id.startsWith("weather.") || id.startsWith("sensor.") && ["temperature","humidity","illuminance","irradiance","power"].includes(String(s.attributes.device_class))))
      .sort(([a],[b])=>Number(b.startsWith("weather."))-Number(a.startsWith("weather."))).slice(0,4);
    const solar=p.solar?this.solarEntries.filter(entry=>!p.inputs.some(i=>i.entry_id===entry.id)):[];
    if (!options.length && !solar.length) return nothing;
    return html`<details><summary>${fr?"Sources suggérées":"Suggested sources"} · ${options.length+solar.length}</summary>
      <p class="muted">${fr?"Autoriser la lecture pour ce projet. Le moteur vérifiera le gain.":"Allow access for this project. The engine will measure the gain."}</p>
      ${solar.map(entry=>html`<button type="button" class="small" @click=${()=>this.updateSetting("inputs",[...p.inputs,
        {kind:"solar",entity:"",entry_id:entry.id,attribute:"",history_entity:p.target,field:String(this.hass?.states[p.target]?.attributes.unit_of_measurement).endsWith("Wh")?"wh_period":"watts",timestamp_key:"datetime",value_key:"value"}])}>
        + ${fr?"Autoriser":"Allow"} · Forecast.Solar · ${entry.name}</button>`)}
      ${options.map(([entity,s])=>html`<button style="margin-top:8px;overflow-wrap:anywhere" type="button" class="small"
        @click=${()=>this.updateSetting("inputs",[...p.inputs,{kind:entity.startsWith("weather.")?"weather":"history",entity,
          entry_id:"",attribute:"",history_entity:"",field:p.solar?"cloud_coverage":"temperature",timestamp_key:"datetime",value_key:"value"}])}>
          + ${fr?"Autoriser":"Allow"} · ${s.attributes.friendly_name??entity}</button>`)}
    </details>`;
  }

  render() {
    const project = this.project;
    const intervals: [string, string][] = [["60", this.t("1 hour")]];
    if (this.quarterHourAvailable || project.step_minutes === 15) intervals.push(["15", "15 minutes"]);
    const addInput = () => this.updateSetting("inputs", [...project.inputs, {
      kind: "history", entity: "", history_entity: "", entry_id: "", attribute: "", field: "temperature",
      timestamp_key: "datetime", value_key: "value",
    }]);
    return html`<form class="box" @submit=${(event: Event) => { event.preventDefault(); this.emit("save-project"); }}>
      <fieldset ?disabled=${this.busy}>
      <h2>${this.saved ? this.t("Project settings") : this.t("Forecast settings")}</h2>
      ${!this.saved && this.engines.length > 1 ? this.options("Engine", this.engineId,
        this.engines.map(e => [e.id, e.name]), id => this.emit("engine-change", id)) : nothing}
      ${this.saved ? this.field(this.t("Name"), project.name, name => this.updateSetting("name", name), true) : nothing}
      ${this.entity(this.t("Target entity"), project.target, "target", target => this.emit("project-change",{...project,target,weights:{curve:1},tolerances:{},threshold:null,inputs:[],solar:false}))}
      ${this.objectives()}
      ${this.suggestions()}
      ${project.expert?html`<label>${this.saved ? this.t("Project model") : this.t("Model")}<select .value=${project.model}
        @change=${(event: Event) => this.updateSetting("model", (event.target as HTMLSelectElement).value)}>
        ${modelOptions(this.models, project.model,this.hass?.language)}
      </select></label>`:nothing}
      <div class="pair">
        ${this.options(this.t("Interval"), String(project.step_minutes), intervals,
          step => this.updateSetting("step_minutes", Number(step)))}
        ${this.count(this.t("Horizon (hours)"), "horizon_hours", 1, 168)}
        ${this.count(this.t("History (days)"), "history_days", 1, 90)}
        ${this.saved ? this.count(this.t("Refresh (minutes)"), "refresh_minutes", 15, 1440) : nothing}
      </div>
      ${project.target && project.step_minutes === 60 && !this.quarterHourAvailable
        ? html`<small>${this.quarterHourAvailable === false
          ? this.t("Recorder has too few 15-minute observations for this target.")
          : this.t("Preview history to check if 15-minute intervals are available.")}</small>` : nothing}
      <details ?open=${project.inputs.length > 0 || project.solar}>
        <summary>${this.t("Inputs and solar")}</summary>
        ${project.inputs.map((input, index) => this.inputRow(input, index))}
        <button type="button" class="small" ?disabled=${this.busy || project.inputs.length >= 8}
          @click=${addInput}>${this.t("Add input")}</button>
        <div style="margin-top: 12px">
          ${this.options(this.t("Target type"), project.mode, [
            ["auto", this.t("Automatic")], ["measurement", this.t("Measurement")], ["counter", this.t("Cumulative counter")],["interval",this.hass?.language?.startsWith("fr")?"Quantité par intervalle":"Amount per interval"],
          ], mode => this.updateSetting("mode", mode as Settings["mode"]))}
        </div>
        <label class="check" style="margin-top: 12px"><input type="checkbox" .checked=${project.solar}
          @change=${(event: Event) => this.updateSetting("solar", (event.target as HTMLInputElement).checked)}>
          ${this.t("Solar forecast for the Energy dashboard")}
        </label>
      </details>
      <div class="actions">
        <button type="button" ?disabled=${this.busy || !project.target} @click=${() => this.emit("preview-project")}>${this.t("Preview history")}</button>
        ${this.saved ? html`<button type="button" ?disabled=${this.busy} @click=${() => this.emit("delete-project")}>${this.t("Delete project")}</button>` : nothing}
      </div>
      ${this.saved ? nothing : this.field(this.t("Project name (for saving)"), project.name, name => this.updateSetting("name", name), true)}
      <button class="save ${this.saved ? "primary" : ""}" type="submit" ?disabled=${this.busy || !this.engineId || !project.target}>
        ${this.saved ? this.t("Save project") : this.t("Save as project")}
      </button>
      </fieldset>
    </form>`;
  }
}

if (!customElements.get("local-forecast-settings")) customElements.define("local-forecast-settings", ProjectSettings);

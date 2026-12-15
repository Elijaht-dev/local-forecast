import { localize } from "./locale";
import { html, nothing } from "lit";
import type { Model } from "./types";

export function modelOptions(models: Model[], selected: string,language?:string) {
  const group = (label: string, items: Model[]) => items.length ? html`
    <optgroup label=${localize(language,label)}>${items.map(model => html`
      <option value=${model.id} ?selected=${model.id === selected}>${localize(language,model.label)}</option>`)}</optgroup>` : nothing;
  return html`
    ${group("Automatic", models.filter(model => model.id === "auto"))}
    ${group("Installed models", models.filter(model => model.installed && !model.baseline))}
    ${group("Built-in models", models.filter(model => model.id !== "auto" && model.installed && model.baseline))}
    ${group("Available to install", models.filter(model => !model.installed))}
    ${selected && !models.some(model => model.id === selected) ? html`
      <optgroup label="Unavailable on this engine"><option selected disabled value=${selected}>${selected}</option></optgroup>` : nothing}`;
}

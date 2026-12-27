// What a person tracks, after setup: the routes in app/api/settings.py.
import { request, type Schemas } from "./client";

export type Settings = Schemas["SettingsOut"];
export type SettingsIn = Schemas["SettingsIn"];

export function getSettings(): Promise<Settings> {
  return request("GET", "/settings");
}

// Replaces them as a whole; the answer is the settings as they now are.
export function saveSettings(settings: SettingsIn): Promise<Settings> {
  return request("PUT", "/settings", settings);
}

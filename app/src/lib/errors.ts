import type { Key } from "../i18n";

const NO_MODEL = /(?:^['"]?(?:checkpoint|lora|text_encoder|pixel_upscaler|latent_upscaler|controlnet|plato_key|vae) not found: |^outpaint_lora:)(.+?)['"]?$/;
const TELA_NO_MODEL = /^tela: [\w -]+ '([^'\n]+)' not found \(searched: /m;
/** The model an error is about, when it is one that is not on this computer. */
export const noModel = (e: unknown) => { const m = e instanceof Error ? e.message : String(e); return (NO_MODEL.exec(m) ?? TELA_NO_MODEL.exec(m))?.[1] ?? ""; };

/** tela itself is not here. */
export const noTela = (e: unknown) => /no_tela$/.test(e instanceof Error ? e.message : String(e));

/** What the core says when something cannot be done, in the user's words. Anything else is shown as it comes. */
const KNOWN: [RegExp, Key][] = [
  [/^character_exists:(.*)$/, "err.characterExists"], [/^a character needs a name$/, "err.needsName"], [/^name is empty$/, "err.needsName"],
  [/^project_in_use(?::(.*))?$/, "err.projectInUse"], [/^the scratch project cannot be deleted$/, "err.scratch"], [/^no such project: (.*)$/, "err.noProject"], [/^(?:cannot make a project in|not a full path:) (.*)$/, "err.projectPlace"],
  [/^file not found(?:: (.*))?$/, "err.noFile"], [/^no such file$/, "err.noFile"], [/^empty file: (.*)$/, "err.emptyFile"], [/^(?:unsupported file: (.*)|not a picture, video or sound)$/, "err.fileType"],
  [/^cannot open this zip/, "err.zip"], [/^not a Forgehub project zip$/, "err.zip"], [/^choose a \.zip file$/, "err.zipName"], [/^the shot is not on this route$/, "act.notOnRoute"],
  [/^this shot has no version yet$/, "err.noVersion"], [/^a scene needs at least one route$/, "route.lastOne"], [/^last_scene$/, "err.lastScene"], [/^link_back$/, "err.linkBack"], [/^cut_outside$/, "err.cutOutside"], [/^not in the trash$/, "err.notInTrash"],
  [/^no such (?:shot|route|scene|asset|character|film|set|stage|version|revision|note)/, "err.gone"], [/^the project file is damaged/, "err.damaged"],
  [/\[Errno 28\]|No space left on device/, "err.diskFull"], [/^(?:PermissionError: )?\[Errno 13\].*?'(.*)'$/, "err.permission"], [/^Failed to fetch$/, "err.offline"],
  [/missing:ace\b/, "snd.no.ace"], [/missing:voice\b/, "snd.no.voice"], [/missing:audio_python\b/, "snd.no.audio_python"], [/missing:vocal_model\b/, "snd.no.vocal_model"], [/missing:whisper_model\b/, "snd.no.whisper_model"],
  [/tela_old:([\d.]+)$/, "err.telaOld"], [/lora_blocks:(.*)$/, "err.loraBlocks"],
  [/^library_busy:(.*)$/, "err.libBusy"], [/^folder_name:(.*)$/, "err.folderName"], [/^folder_exists:(.*)$/, "err.folderExists"], [/^folder_full$/, "err.folderFull"], [/^library_missing:(.*)$/, "err.libMissing"], [/^library_own_material$/, "ps.lib.has"], [/no_tela$/, "err.noTela"], [/tela_in_use$/, "err.telaInUse"], [/^nobody_speaks$/, "err.nobodySpeaks"], [/^no_versions$/, "err.noVersions"], [/^this sound is not on the track/, "err.gone"],
  [/^gpu_full:([^:]+):/, "err.gpuTaken"], [/^gpu_full::([\d.]+):/, "err.gpuFree"], [/^gpu_full:::/, "err.gpuFull"], [/^no_take:(.*)$/, "cannot.no_take"],
  [/face_none$/, "err.faceNone"], [/face_two$/, "err.faceTwo"], [/face_short$/, "err.faceShort"], [/face_parts$/, "err.faceParts"], [/face_pick$/, "err.facePick"], [/face_photos$/, "err.facePhotos"], [/face_photo$/, "err.facePhoto"], [/face_body$/, "err.faceBody"], [/face_picture$/, "err.facePicture"], [/face_(?:failed|save)$/, "err.faceFailed"],
  [/^no_blender$/, "err.noBlender"], [/^(?:EngineError: )?blender_failed:([\s\S]*)$/, "err.blenderFailed"], [/^stage_say$/, "err.stageSay"], [/^stage_no_plan$/, "err.stageNoPlan"], [/^set_empty$/, "err.setEmpty"], [/set_no_list$/, "err.setNoList"], [/^set_say$/, "err.setSay"], [/^set_no_view$/, "err.setNoView"], [/^set_source$/, "err.setSource"],
  [/motion_nobody$/, "err.motionNobody"], [/motion_long$/, "err.motionLong"],
  [/rf_nothing$/, "err.rfNothing"], [/rf_start$/, "err.rfStart"], [/rf_regions$/, "err.rfRegions"], [/mask_empty$/, "err.maskEmpty"],
  [NO_MODEL, "err.noModel"], [TELA_NO_MODEL, "err.noModel"], [/^not_a_prompt:([\s\S]*)$/, "err.notPrompt"],
  [/^swap_people_need$/, "err.peopleNeed"], [/^not a recipe file$/, "err.recipeFile"], [/^no_shot_text$/, "err.noShotText"], [/^no_sound$/, "err.noSound"], [/^no_voice:(.*)$/, "err.noVoice"],
];

export function readable(e: unknown, t: (k: Key, v?: Record<string, string | number>) => string): string {
  const m = e instanceof Error ? e.message : String(e);
  const kept = /^kept_(first|raw|latent|parts):([\s\S]*)$/.exec(m);                       // the reason inside is put into words too
  if (kept) return t(kept[1] === "first" ? "err.keptFirst" : kept[1] === "latent" ? "err.keptLatent" : kept[1] === "parts" ? "err.keptParts" : "err.keptRaw", { x: readable(kept[2], t) });
  for (const [re, key] of KNOWN) {
    const hit = re.exec(m);
    if (hit) return t(key, { x: (hit[1] ?? "").split("\\\\").join("\\"), n: hit[1] ?? "" });
  }
  return m;
}

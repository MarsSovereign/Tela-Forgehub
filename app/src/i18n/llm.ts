// Notes added to a request to the writing model; not shown to the user.
export const NOTE_SOUND_LOCKED =
  "（本段的声音已经由程序直接锁定（对白或歌曲已经定好），它不是参考素材：不要用 <Audio n> 之类的标签指代它，不要写 audio reuse / fully_copy 之类的音频说明，也不要编写台词或歌词内容，只写人物的口型、表情和动作跟着正在播放的声音走）";
export const NOTE_SILENT = "（本段静音，不要写台词、对白、音效和音乐）";
export const NOTE_FRAMES = (first: number, last: number) =>
  `（${[first ? `<Picture ${first}> 是这个镜头的首帧` : "", last ? `<Picture ${last}> 是这个镜头的尾帧` : ""].filter(Boolean).join("，")}：画面必须从首帧开始、到尾帧结束，不能改动它们的构图；其余图片只是人物、物品或场景的参考）`;
/** Only the address is filled in: which model to use stays the user's choice. */
export const PLACES: [string, string][] = [["豆包 Doubao", "https://ark.cn-beijing.volces.com/api/v3"], ["DeepSeek", "https://api.deepseek.com/v1"], ["智谱 GLM", "https://open.bigmodel.cn/api/paas/v4"], ["通义 Qwen", "https://dashscope.aliyuncs.com/compatible-mode/v1"],
  ["Kimi", "https://api.moonshot.cn/v1"], ["硅基流动 SiliconFlow", "https://api.siliconflow.cn/v1"], ["OpenRouter", "https://openrouter.ai/api/v1"], ["OpenAI", "https://api.openai.com/v1"], ["Gemini", "https://generativelanguage.googleapis.com/v1beta/openai"],
  ["Ollama", "http://localhost:11434/v1"], ["LM Studio", "http://localhost:1234/v1"]];
/** Opens the requirements of a project; word for word as in the core's shared.py. */
export const BRIEF = "Requirements of the whole project, they hold for every shot. Work them in where they belong in the structure of the prompt and in fitting words; do not copy them as a block and do not put them in front. What is to be avoided is not named in the prompt: describe what is there instead.";
/** The words the program names material with, in both languages (mat.word.*). */
export const AUTO_NAMES = "图|视频|声音|Picture|Video|Sound";

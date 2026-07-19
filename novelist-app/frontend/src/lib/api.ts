/** API client for the Auto Novelist backend. */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  // Use AbortController for timeout on long-running requests
  const timeout = options?.method === "POST" ? 180_000 : 30_000; // 3 min for POST
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      headers: { "Content-Type": "application/json", ...options?.headers },
      signal: controller.signal,
      ...options,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    if (res.status === 204) return undefined as T;
    return res.json();
  } catch (err) {
    if (err instanceof Error) {
      if (err.name === "AbortError") {
        throw new Error(`请求超时：${API_BASE}${path}`);
      }
      if (err.message.startsWith("HTTP") || err.message.includes("Project not found")) {
        throw err;
      }
      throw new Error(`无法连接后端服务：${API_BASE}${path}。请确认 FastAPI 已在 8000 端口启动。`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

// ── SSE streaming helper ──
export function createSSEStream(
  path: string,
  body?: object,
  onChunk?: (text: string) => void,
  onDone?: (data: object) => void,
  onError?: (err: string) => void,
): AbortController {
  const controller = new AbortController();
  let completed = false;

  fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
    signal: controller.signal,
  })
    .then(async (res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const reader = res.body?.getReader();
      if (!reader) throw new Error("No response body");

      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (line.startsWith("event: ")) {
            currentEvent = line.slice(7).trim();
            // Next line should be the data
            continue;
          }
          if (line.startsWith("data: ")) {
            const data = line.slice(6);
            // Determine event type context — simple state machine
            try {
              const parsed = JSON.parse(data);
              if (currentEvent === "error" || parsed.error) {
                onError?.(parsed.error || parsed.message || "Stream failed");
              } else if (currentEvent === "done" || parsed.status === "completed" || parsed.status === "polished" || parsed.status === "expanded") {
                completed = true;
                onDone?.(parsed);
              }
            } catch {
              // It's a plain text chunk
              if (currentEvent !== "error" && data && data !== "[DONE]") {
                onChunk?.(data);
              }
            }
            currentEvent = "message";
          }
        }
      }
      if (!completed) {
        onDone?.({});
      }
    })
    .catch((err) => {
      if (err.name !== "AbortError") {
        onError?.(err.message);
      }
    });

  return controller;
}

// ── Project APIs ──
export interface ProjectListItem {
  id: number;
  title: string;
  genre: string;
  status: string;
  total_chapters: number;
  completed_chapters: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectData {
  id: number;
  title: string;
  genre: string;
  genre_summary: string | null;
  protagonist_type: string | null;
  protagonist_info: string | null;
  core_conflict: string | null;
  protagonist_drive: string | null;
  worldview: string | null;
  perspective: string | null;
  tone: string | null;
  core_theme: string | null;
  target_audience: string | null;
  style_references: string | null;
  total_chapters: number;
  min_words_per_chapter: number;
  writing_mode: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export const api = {
  // Projects
  listProjects: () => request<ProjectListItem[]>("/projects"),
  getProject: (id: number) => request<ProjectData>(`/projects/${id}`),
  createProject: (data: object) =>
    request<ProjectData>("/projects", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  updateProject: (id: number, data: object) =>
    request<ProjectData>(`/projects/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  deleteProject: (id: number) =>
    request<void>(`/projects/${id}`, { method: "DELETE" }),

  // Chapters
  listChapters: (projectId: number) =>
    request<ChapterData[]>(`/projects/${projectId}/chapters`),
  getChapter: (projectId: number, chapterNum: number) =>
    request<ChapterData>(`/projects/${projectId}/chapters/${chapterNum}`),
  updateChapter: (projectId: number, chapterNum: number, data: object) =>
    request<ChapterData>(
      `/projects/${projectId}/chapters/${chapterNum}`,
      { method: "PUT", body: JSON.stringify(data) },
    ),

  // Characters
  listCharacters: (projectId: number) =>
    request<CharacterData[]>(`/projects/${projectId}/characters`),
  createCharacter: (projectId: number, data: object) =>
    request<CharacterData>(`/projects/${projectId}/characters`, {
      method: "POST",
      body: JSON.stringify(data),
    }),
  generateCharacters: (projectId: number) =>
    request<CharacterData[]>(
      `/projects/${projectId}/characters/generate`,
      { method: "POST" },
    ),

  // Outline
  listOutline: (projectId: number) =>
    request<OutlineNodeData[]>(`/projects/${projectId}/outline`),
  generateOutline: (projectId: number) =>
    request<OutlineNodeData[]>(
      `/projects/${projectId}/outline/generate`,
      { method: "POST" },
    ),
  reorderOutline: (projectId: number, order: number[]) =>
    request<void>(`/projects/${projectId}/outline/reorder`, {
      method: "PUT",
      body: JSON.stringify({ order }),
    }),

  // AI
  generateTitles: (data: { genre: string; genre_summary: string; protagonist_info?: string; core_conflict?: string }) =>
    request<{ titles: string[] }>("/ai/generate-title", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // Preferences
  getPreferences: () => request<Record<string, unknown>>("/preferences"),
  updatePreferences: (data: object) =>
    request<Record<string, unknown>>("/preferences", {
      method: "PUT",
      body: JSON.stringify(data),
    }),

  // Orchestration
  startOrchestration: (projectId: number, writingMode = "serial", batchSize = 6) =>
    request<{ status: string; message: string }>(
      `/projects/${projectId}/orchestrate/start`,
      {
        method: "POST",
        body: JSON.stringify({ writing_mode: writingMode, batch_size: batchSize }),
      },
    ),
  getOrchestrationStatus: (projectId: number) =>
    request<OrchestrationStatusData>(
      `/projects/${projectId}/orchestrate/status`,
    ),
  cancelOrchestration: (projectId: number) =>
    request<{ status: string }>(
      `/projects/${projectId}/orchestrate/cancel`,
      { method: "POST" },
    ),

  // Health
  health: () => request<{ status: string }>("/health"),
};

export interface ChapterData {
  id: number;
  project_id: number;
  number: number;
  title: string;
  content: string | null;
  status: string;
  word_count: number;
  min_words: number | null;
  retry_count: number;
  hook_type: string | null;
  suspense_type: string | null;
  hook_preview: string | null;
  chapter_summary: string | null;
  created_at: string;
  updated_at: string;
}

export interface CharacterData {
  id: number;
  project_id: number;
  name: string;
  role: string;
  profile: Record<string, unknown>;
  notes: string | null;
  created_at: string;
}

export interface OutlineNodeData {
  id: number;
  project_id: number;
  chapter_number: number;
  sort_order: number;
  title: string;
  core_event: string | null;
  hook_type: string | null;
  suspense_type: string | null;
  characters_involved: string[] | null;
  notes: string | null;
  created_at: string;
}

// ── Orchestration ──

export interface OrchestrationStatusData {
  project_id: number;
  phase: number;
  run_status: string;
  total_chapters: number;
  completed_chapters: number;
  current_chapter: number | null;
  current_chapter_title: string | null;
  current_action: string | null;
  notification: string;
  errors: string[];
  started_at: string | null;
}

export interface OrchestrationEvent {
  event: string;
  timestamp?: string;
  chapter_number?: number;
  chapter_title?: string;
  word_count?: number;
  message?: string;
  data?: Record<string, unknown>;
  total_chapters?: number;
  completed_chapters?: number;
  passed?: number;
  failed?: number;
  total_words?: number;
  outline_count?: number;
  character_count?: number;
}

export function createOrchestrationStream(
  projectId: number,
  handlers: {
    onEvent?: (event: OrchestrationEvent) => void;
    onDone?: (event: OrchestrationEvent) => void;
    onError?: (err: string) => void;
  },
): AbortController {
  const controller = new AbortController();
  const { onEvent, onDone, onError } = handlers;

  fetch(`${API_BASE}/projects/${projectId}/orchestrate/stream`, {
    signal: controller.signal,
  })
    .then(async (res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const reader = res.body?.getReader();
      if (!reader) throw new Error("No response body");

      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (line.startsWith("event: ")) {
            currentEvent = line.slice(7).trim();
            continue;
          }
          if (line.startsWith("data: ")) {
            const data = line.slice(6);
            try {
              const parsed: OrchestrationEvent = JSON.parse(data);
              parsed.event = currentEvent;

              if (currentEvent === "done") {
                onDone?.(parsed);
              } else {
                onEvent?.(parsed);
              }
            } catch {
              // Skip unparseable lines
            }
            currentEvent = "message";
          }
        }
      }
    })
    .catch((err) => {
      if (err.name !== "AbortError") {
        onError?.(err.message);
      }
    });

  return controller;
}

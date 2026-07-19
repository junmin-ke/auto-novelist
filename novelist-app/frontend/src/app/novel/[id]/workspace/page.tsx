"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import ChapterEditor from "@/components/editor/ChapterEditor";
import {
  api,
  ChapterData,
  CharacterData,
  createOrchestrationStream,
  createSSEStream,
  OrchestrationEvent,
  OutlineNodeData,
  ProjectData,
} from "@/lib/api";

const CHAPTER_STATUS_ICON: Record<string, string> = {
  pending: "⬜",
  in_progress: "🔵",
  completed: "✅",
  failed: "❌",
};

export default function WorkspacePage() {
  const params = useParams();
  const router = useRouter();
  const projectId = parseInt(params?.id as string);

  // ── State ──
  const [project, setProject] = useState<ProjectData | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [chapters, setChapters] = useState<ChapterData[]>([]);
  const [characters, setCharacters] = useState<CharacterData[]>([]);
  const [outline, setOutline] = useState<OutlineNodeData[]>([]);
  const [activeChapter, setActiveChapter] = useState<ChapterData | null>(null);
  const [activeChapterNum, setActiveChapterNum] = useState(1);

  // Streaming state
  const [isGenerating, setIsGenerating] = useState(false);
  const [streamContent, setStreamContent] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  // Orchestration state
  const [isOrchestrating, setIsOrchestrating] = useState(false);
  const [orchestration, setOrchestration] = useState<OrchestrationEvent | null>(null);
  const orchAbortRef = useRef<AbortController | null>(null);

  // Editor state
  const [editorContent, setEditorContent] = useState("");
  const [editorHtml, setEditorHtml] = useState("");

  // Right panel
  const [rightTab, setRightTab] = useState("chars");

  // ── Data Loading ──

  const loadProject = useCallback(async () => {
    const p = await api.getProject(projectId);
    setProject(p);
    return p;
  }, [projectId]);

  const loadChapters = useCallback(async () => {
    const chs = await api.listChapters(projectId);
    setChapters(chs);
    // Auto-select first pending or first chapter
    const pending = chs.find((c) => c.status === "pending" || c.status === "in_progress");
    const target = pending || chs[0];
    if (target) {
      setActiveChapterNum(target.number);
      setActiveChapter(target);
      setEditorContent(target.content || "");
    }
    return chs;
  }, [projectId]);

  const loadCharacters = useCallback(async () => {
    try {
      const chars = await api.listCharacters(projectId);
      setCharacters(chars);
    } catch {
      // No characters yet — that's fine
    }
  }, [projectId]);

  const loadOutline = useCallback(async () => {
    try {
      const nodes = await api.listOutline(projectId);
      setOutline(nodes);
    } catch {
      // No outline yet
    }
  }, [projectId]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.getProject(projectId),
      api.listChapters(projectId),
      api.listCharacters(projectId).catch(() => []),
      api.listOutline(projectId).catch(() => []),
    ]).then(([loadedProject, loadedChapters, loadedCharacters, loadedOutline]) => {
      if (cancelled) return;
      setProject(loadedProject);
      setChapters(loadedChapters);
      setCharacters(loadedCharacters);
      setOutline(loadedOutline);
      const target = loadedChapters.find(
        (chapter) => chapter.status === "pending" || chapter.status === "in_progress",
      ) || loadedChapters[0];
      if (target) {
        setActiveChapterNum(target.number);
        setActiveChapter(target);
        setEditorContent(target.content || "");
      }
    }).catch((err) => {
      if (cancelled) return;
      console.error(err);
      setLoadError(err instanceof Error ? err.message : "加载工作台失败");
    });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  // ── Interrupt-resume detection ──
  const isInterrupted =
    project?.status === "in_progress" || project?.status === "validating";
  const hasPendingChapters = chapters.some(
    (c) => c.status === "pending" || c.status === "in_progress" || c.status === "failed",
  );

  // ── Chapter Navigation ──

  const switchChapter = (num: number) => {
    const ch = chapters.find((c) => c.number === num);
    if (ch) {
      setActiveChapterNum(num);
      setActiveChapter(ch);
      setEditorContent(ch.content || "");
    }
  };

  // ── AI Generation ──

  const handleGenerate = () => {
    if (isGenerating) {
      // Cancel generation
      abortRef.current?.abort();
      setIsGenerating(false);
      return;
    }

    setIsGenerating(true);
    setStreamContent("");

    const controller = createSSEStream(
      `/projects/${projectId}/chapters/${activeChapterNum}/generate`,
      {},
      (chunk) => {
        setStreamContent((current) => current + chunk);
      },
      () => {
        setIsGenerating(false);
        setStreamContent("");
        // Reload chapters to get updated content
        loadChapters();
      },
      (err) => {
        console.error("Generation error:", err);
        setIsGenerating(false);
        setStreamContent("");
      },
    );

    abortRef.current = controller;
  };

  const handlePolish = () => {
    if (isGenerating) return;
    setIsGenerating(true);
    setStreamContent("");

    const controller = createSSEStream(
      `/projects/${projectId}/chapters/${activeChapterNum}/polish`,
      {},
      (chunk) => setStreamContent((current) => current + chunk),
      () => {
        setIsGenerating(false);
        setStreamContent("");
        loadChapters();
      },
      (err) => {
        console.error("Polish error:", err);
        setIsGenerating(false);
        setStreamContent("");
      },
    );
    abortRef.current = controller;
  };

  const handleExpand = () => {
    if (isGenerating) return;
    setIsGenerating(true);
    setStreamContent("");

    const controller = createSSEStream(
      `/projects/${projectId}/chapters/${activeChapterNum}/expand`,
      {},
      (chunk) => setStreamContent((current) => current + chunk),
      () => {
        setIsGenerating(false);
        setStreamContent("");
        loadChapters();
      },
      (err) => {
        console.error("Expand error:", err);
        setIsGenerating(false);
        setStreamContent("");
      },
    );
    abortRef.current = controller;
  };

  // ── Generate Outline & Characters ──

  const handleGenerateOutline = async () => {
    try {
      await api.generateOutline(projectId);
      await loadOutline();
      await loadChapters();
    } catch (err) {
      console.error("Outline generation failed:", err);
    }
  };

  const handleGenerateCharacters = async () => {
    try {
      await api.generateCharacters(projectId);
      await loadCharacters();
    } catch (err) {
      console.error("Character generation failed:", err);
    }
  };

  // ── Save manual edits ──

  const handleSaveEdits = async () => {
    try {
      await api.updateChapter(projectId, activeChapterNum, {
        content: editorHtml,
      });
    } catch (err) {
      console.error("Save failed:", err);
    }
  };

  // ── Orchestration (auto-write all) ──

  const handleAutoWrite = () => {
    if (isOrchestrating) {
      // Cancel
      orchAbortRef.current?.abort();
      api.cancelOrchestration(projectId).catch(() => {});
      setIsOrchestrating(false);
      setOrchestration(null);
      return;
    }

    setIsOrchestrating(true);
    setOrchestration({ event: "starting", message: "正在启动编排..." });

    const controller = createOrchestrationStream(
      projectId,
      {
        onEvent: (evt) => {
          setOrchestration(evt);
          // Auto-reload chapters on chapter completion
          if (evt.event === "chapter_completed" || evt.event === "chapter_failed") {
            loadChapters();
            loadOutline();
          }
          if (evt.event === "planning_complete") {
            loadChapters();
            loadOutline();
            loadCharacters();
          }
          if (evt.event === "validation_complete") {
            loadChapters();
          }
        },
        onDone: (evt) => {
          setOrchestration(evt);
          setIsOrchestrating(false);
          loadChapters();
          loadOutline();
          loadCharacters();
          loadProject();
        },
        onError: (err) => {
          console.error("Orchestration error:", err);
          setOrchestration({ event: "error", message: err });
          setIsOrchestrating(false);
        },
      },
    );

    orchAbortRef.current = controller;

    // Fire start request
    api.startOrchestration(projectId, project?.writing_mode || "serial").catch((err) => {
      console.error("Failed to start orchestration:", err);
      setOrchestration({ event: "error", message: err.message });
      setIsOrchestrating(false);
    });
  };

  // ── Compute display content ──
  const displayContent = editorContent + streamContent;

  // ── Render ──

  if (loadError) {
    return (
      <div className="flex min-h-screen items-center justify-center px-4">
        <div className="max-w-xl text-center">
          <h1 className="text-xl font-semibold mb-3">工作台加载失败</h1>
          <p className="text-sm text-muted-foreground mb-6">{loadError}</p>
          <div className="flex justify-center gap-3">
            <Button variant="outline" onClick={() => router.push("/")}>
              返回项目列表
            </Button>
            <Button onClick={() => window.location.reload()}>重试</Button>
          </div>
        </div>
      </div>
    );
  }

  if (!project) {
    return (
      <div className="flex items-center justify-center min-h-screen text-muted-foreground">
        加载中...
      </div>
    );
  }

  return (
    <div className="flex flex-col h-[calc(100vh-3.5rem)]">
      {/* ── Orchestration Progress Bar ── */}
      {isOrchestrating && orchestration && (
        <div className="shrink-0 bg-primary/5 border-b px-4 py-2">
          <div className="flex items-center gap-3">
            <div className="animate-spin text-sm">⏳</div>
            <div className="text-sm font-medium">
              {orchestration.event === "planning_started" && "正在规划大纲和人物..."}
              {orchestration.event === "planning_complete" && "规划完成，开始写作..."}
              {orchestration.event === "writing_started" && `开始自动写作（共 ${orchestration.total_chapters} 章）...`}
              {orchestration.event === "chapter_started" &&
                `正在创作第 ${orchestration.chapter_number} 章 · ${orchestration.chapter_title || ""}`}
              {orchestration.event === "chapter_completed" &&
                `✅ 第 ${orchestration.chapter_number} 章完成（${orchestration.word_count} 字）`}
              {orchestration.event === "validation_started" && "正在校验章节字数..."}
              {orchestration.event === "validation_complete" && "校验完成！"}
              {orchestration.event === "starting" && "正在启动编排..."}
              {orchestration.event === "error" && `❌ ${orchestration.message}`}
            </div>
            {orchestration.event === "writing_started" && (
              <div className="text-xs text-muted-foreground">
                {chapters.filter((c) => c.status === "completed").length}/{orchestration.total_chapters || chapters.length} 章
              </div>
            )}
            <Button
              variant="ghost"
              size="sm"
              className="ml-auto text-xs"
              onClick={handleAutoWrite}
            >
              ⏹ 停止
            </Button>
          </div>
        </div>
      )}

      {/* ── Interrupt-Resume Banner ── */}
      {!isOrchestrating && isInterrupted && hasPendingChapters && (
        <div className="shrink-0 bg-amber-50 dark:bg-amber-950 border-b border-amber-200 dark:border-amber-800 px-4 py-2">
          <div className="flex items-center gap-3">
            <span className="text-amber-600">⚠️</span>
            <span className="text-sm text-amber-800 dark:text-amber-200">
              项目在上次写作中中断。
              {chapters.filter((c) => c.status === "completed").length}/
              {chapters.length} 章已完成。
            </span>
            <Button
              variant="outline"
              size="sm"
              className="text-xs"
              onClick={handleAutoWrite}
            >
              ▶ 继续写作
            </Button>
          </div>
        </div>
      )}

      <div className="flex flex-1 min-h-0">
      {/* ── Left Sidebar: Chapter List ── */}
      <aside className="w-56 border-r bg-card flex flex-col shrink-0">
        <div className="p-3 border-b flex items-center justify-between">
          <h2 className="font-semibold text-sm truncate">{project.title}</h2>
          <Tooltip>
            <TooltipTrigger
              className="inline-flex items-center justify-center rounded-lg h-7 w-7 hover:bg-muted transition-colors"
              onClick={() => router.push(`/novel/${projectId}/setup`)}
              aria-label="编辑项目设置"
            >
              ⚙️
            </TooltipTrigger>
            <TooltipContent>编辑项目设置</TooltipContent>
          </Tooltip>
        </div>

        <ScrollArea className="flex-1">
          <div className="p-2 space-y-1">
            {chapters.length === 0 && (
              <div className="p-4 text-center text-sm text-muted-foreground">
                <p className="mb-2">尚无章节</p>
                <Button size="sm" variant="outline" onClick={handleGenerateOutline}>
                  生成大纲
                </Button>
              </div>
            )}
            {chapters.map((ch) => (
              <button
                key={ch.number}
                onClick={() => switchChapter(ch.number)}
                className={`w-full text-left px-3 py-2 rounded-md text-sm transition-colors flex items-center gap-2 ${
                  ch.number === activeChapterNum
                    ? "bg-primary/10 text-primary font-medium"
                    : "hover:bg-muted"
                }`}
              >
                <span>{CHAPTER_STATUS_ICON[ch.status] || "⬜"}</span>
                <span className="truncate flex-1">
                  第{ch.number}章
                  {ch.title && ` · ${ch.title}`}
                </span>
                {ch.word_count > 0 && (
                  <span className="text-xs text-muted-foreground shrink-0">
                    {ch.word_count}
                  </span>
                )}
              </button>
            ))}
          </div>
        </ScrollArea>

        <div className="p-2 border-t">
          <div className="text-xs text-muted-foreground mb-1">
            进度：{chapters.filter((c) => c.status === "completed").length}/
            {chapters.length} 章
          </div>
          <div className="h-1.5 bg-secondary rounded-full overflow-hidden">
            <div
              className="h-full bg-primary rounded-full transition-all"
              style={{
                width: `${chapters.length ? (chapters.filter((c) => c.status === "completed").length / chapters.length) * 100 : 0}%`,
              }}
            />
          </div>
        </div>
      </aside>

      {/* ── Center: Writing Area ── */}
      <main className="flex-1 flex flex-col min-w-0">
        {/* Top bar */}
        <div className="border-b px-4 py-2 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-3">
            <h1 className="font-semibold">
              第{activeChapterNum}章
              {activeChapter?.title && ` · ${activeChapter.title}`}
            </h1>
            {activeChapter && (
              <Badge variant="secondary" className="text-xs">
                {activeChapter.status === "completed"
                  ? `✅ ${activeChapter.word_count}字`
                  : activeChapter.status === "in_progress"
                  ? "🔵 生成中"
                  : "⬜ 待创作"}
              </Badge>
            )}
          </div>
          <div className="flex items-center gap-2">
            {/* Chapter navigation */}
            <Button
              variant="outline"
              size="sm"
              disabled={activeChapterNum <= 1}
              onClick={() => switchChapter(activeChapterNum - 1)}
            >
              ← 上一章
            </Button>
            <span className="text-sm text-muted-foreground">
              {activeChapterNum}/{chapters.length}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={activeChapterNum >= chapters.length}
              onClick={() => switchChapter(activeChapterNum + 1)}
            >
              下一章 →
            </Button>
          </div>
        </div>

        {/* Editor area */}
        <div className="flex-1 overflow-auto px-8 py-6">
          {chapters.length === 0 ? (
            <div className="flex flex-col items-center justify-center min-h-[60vh] text-muted-foreground gap-4">
              <div className="text-6xl">📝</div>
              <h2 className="text-xl font-semibold">尚未创建大纲</h2>
              <p className="text-sm">
                先生成大纲和人物，然后 AI 将逐章为你创作
              </p>
              <div className="flex gap-3">
                <Button onClick={handleGenerateOutline}>
                  🤖 生成大纲
                </Button>
                <Button variant="outline" onClick={handleGenerateCharacters}>
                  👤 生成人物
                </Button>
              </div>
            </div>
          ) : (
            <ChapterEditor
              content={displayContent}
              editable={!isGenerating}
              onUpdate={(html) => setEditorHtml(html)}
            />
          )}
        </div>

        {/* Bottom action bar */}
        {chapters.length > 0 && (
          <div className="border-t px-4 py-3 flex items-center justify-between shrink-0 bg-card">
            <div className="flex items-center gap-2 flex-1 min-w-0">
              {activeChapter?.hook_preview && (
                <div className="text-sm text-muted-foreground truncate">
                  💡 悬念钩子：{activeChapter.hook_preview}
                </div>
              )}
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {activeChapter?.content && (
                <>
                  <Button variant="outline" size="sm" onClick={handleSaveEdits}>
                    💾 保存
                  </Button>
                  <Button variant="outline" size="sm" onClick={handlePolish}>
                    ✨ 润色去AI味
                  </Button>
                  {activeChapter.word_count > 0 &&
                    activeChapter.word_count <
                      (project.min_words_per_chapter || 3000) && (
                      <Button variant="outline" size="sm" onClick={handleExpand}>
                        📈 扩展字数
                      </Button>
                    )}
                </>
              )}
              <Button
                size="sm"
                onClick={handleGenerate}
                variant={isGenerating ? "destructive" : "default"}
                disabled={isOrchestrating}
              >
                {isGenerating
                  ? "⏹ 停止生成"
                  : activeChapter?.content
                  ? "🔄 重写本章"
                  : "🤖 AI 生成本章"}
              </Button>
              <Button
                size="sm"
                onClick={handleAutoWrite}
                variant={isOrchestrating ? "destructive" : "secondary"}
                className="font-medium"
              >
                {isOrchestrating ? "⏹ 停止" : "🚀 自动写完"}
              </Button>
            </div>
          </div>
        )}
      </main>

      {/* ── Right Panel: Characters + Stats ── */}
      <aside className="w-72 border-l bg-card flex flex-col shrink-0">
        <Tabs
          value={rightTab}
          onValueChange={setRightTab}
          className="flex flex-col h-full"
        >
          <div className="border-b px-3 pt-3">
            <TabsList className="w-full">
              <TabsTrigger value="chars" className="flex-1 text-xs">
                👤 角色
              </TabsTrigger>
              <TabsTrigger value="outline" className="flex-1 text-xs">
                📋 大纲
              </TabsTrigger>
              <TabsTrigger value="stats" className="flex-1 text-xs">
                📊 统计
              </TabsTrigger>
            </TabsList>
          </div>

          <TabsContent value="chars" className="flex-1 overflow-auto p-0 m-0">
            <ScrollArea className="h-full">
              <div className="p-3 space-y-3">
                {characters.length === 0 ? (
                  <div className="text-center py-8 text-sm text-muted-foreground">
                    <p className="mb-2">暂无人物档案</p>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={handleGenerateCharacters}
                    >
                      🤖 生成人物
                    </Button>
                  </div>
                ) : (
                  characters.map((char) => (
                    <Card key={char.id} className="text-sm">
                      <CardHeader className="p-3 pb-1">
                        <CardTitle className="text-sm flex items-center gap-2">
                          <span>
                            {char.role === "protagonist"
                              ? "🌟"
                              : char.role === "antagonist"
                              ? "🌑"
                              : "👤"}
                          </span>
                          {char.name}
                          <Badge variant="secondary" className="text-[10px]">
                            {char.role === "protagonist"
                              ? "主角"
                              : char.role === "antagonist"
                              ? "反派"
                              : "配角"}
                          </Badge>
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="p-3 pt-0">
                        {char.profile &&
                          typeof char.profile === "object" &&
                          Object.entries(char.profile).map(([key, val]) => (
                            <div key={key} className="text-xs text-muted-foreground mt-1">
                              <span className="font-medium">{key}：</span>
                              {typeof val === "string"
                                ? val.length > 60
                                  ? val.slice(0, 60) + "..."
                                  : val
                                : String(val)}
                            </div>
                          ))}
                        {char.notes && (
                          <p className="text-xs text-muted-foreground mt-1 italic">
                            {char.notes}
                          </p>
                        )}
                      </CardContent>
                    </Card>
                  ))
                )}
              </div>
            </ScrollArea>
          </TabsContent>

          <TabsContent value="outline" className="flex-1 overflow-auto p-0 m-0">
            <ScrollArea className="h-full">
              <div className="p-3 space-y-2">
                {outline.length === 0 ? (
                  <div className="text-center py-8 text-sm text-muted-foreground">
                    <p className="mb-2">暂无大纲</p>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={handleGenerateOutline}
                    >
                      🤖 生成大纲
                    </Button>
                  </div>
                ) : (
                  outline.map((node) => (
                    <button
                      key={node.id}
                      onClick={() => switchChapter(node.chapter_number)}
                      className={`w-full text-left p-2 rounded-md text-xs transition-colors ${
                        node.chapter_number === activeChapterNum
                          ? "bg-primary/10"
                          : "hover:bg-muted"
                      }`}
                    >
                      <div className="font-medium">
                        第{node.chapter_number}章 · {node.title}
                      </div>
                      {node.core_event && (
                        <div className="text-muted-foreground mt-0.5 line-clamp-2">
                          {node.core_event}
                        </div>
                      )}
                      <div className="flex gap-1 mt-1">
                        {node.hook_type && (
                          <Badge variant="secondary" className="text-[10px]">
                            {node.hook_type}
                          </Badge>
                        )}
                        {node.suspense_type && (
                          <Badge variant="secondary" className="text-[10px]">
                            {node.suspense_type}
                          </Badge>
                        )}
                      </div>
                    </button>
                  ))
                )}
              </div>
            </ScrollArea>
          </TabsContent>

          <TabsContent value="stats" className="flex-1 overflow-auto p-0 m-0">
            <div className="p-3 space-y-4">
              <Card>
                <CardHeader className="p-3 pb-1">
                  <CardTitle className="text-sm">项目统计</CardTitle>
                </CardHeader>
                <CardContent className="p-3 pt-0 text-sm space-y-1 text-muted-foreground">
                  <div>总章节：{project.total_chapters}</div>
                  <div>
                    已完成：
                    {chapters.filter((c) => c.status === "completed").length}
                  </div>
                  <div>
                    总字数：
                    {chapters.reduce((sum, c) => sum + (c.word_count || 0), 0)}
                  </div>
                  <div>
                    目标字数/章：{project.min_words_per_chapter}
                  </div>
                  <div>写作模式：{project.writing_mode}</div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="p-3 pb-1">
                  <CardTitle className="text-sm">本章统计</CardTitle>
                </CardHeader>
                <CardContent className="p-3 pt-0 text-sm space-y-1 text-muted-foreground">
                  <div>字数：{activeChapter?.word_count || 0}</div>
                  <div className="flex items-center gap-2">
                    <span>目标：</span>
                    <input
                      type="number"
                      className="w-20 px-1.5 py-0.5 rounded border text-xs"
                      min={500}
                      max={50000}
                      step={100}
                      defaultValue={
                        activeChapter?.min_words ||
                        project.min_words_per_chapter ||
                        3000
                      }
                      key={`target-${activeChapterNum}`}
                      onBlur={async (e) => {
                        const val = parseInt(e.target.value);
                        if (val > 0) {
                          await api.updateChapter(projectId, activeChapterNum, {
                            min_words: val,
                          });
                          loadChapters();
                        }
                      }}
                    />
                    <span className="text-xs">字</span>
                  </div>
                  <div>
                    状态：{activeChapter?.status || "pending"}
                  </div>
                  <div>重试次数：{activeChapter?.retry_count || 0}</div>
                  <div>
                    字数达标：
                    {activeChapter
                      ? activeChapter.word_count >=
                        (activeChapter.min_words ||
                          project.min_words_per_chapter ||
                          3000)
                        ? "✅ 是"
                        : "❌ 否"
                      : "-"}
                  </div>
                </CardContent>
              </Card>
            </div>
          </TabsContent>
        </Tabs>
      </aside>
      </div>
      {/* end flex-1 wrapper */}
    </div>
  );
}

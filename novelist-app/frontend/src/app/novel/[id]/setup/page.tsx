"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, ProjectData } from "@/lib/api";

// ── Constants ──

const GENRES = [
  { value: "悬疑推理", label: "🔍 悬疑推理", desc: "侦探、破案、解谜" },
  { value: "言情", label: "💕 言情", desc: "现代都市 / 古代宫廷 / 穿越时空" },
  { value: "奇幻玄幻", label: "🧙 奇幻玄幻", desc: "魔法、异世界、修真" },
  { value: "科幻未来", label: "🚀 科幻未来", desc: "科技、太空、末世" },
  { value: "武侠仙侠", label: "⚔️ 武侠仙侠 / 历史架空", desc: "江湖、门派、朝堂权谋" },
  { value: "都市现实", label: "🏙️ 都市现实 / 成长", desc: "生活、职场、社会" },
];

const PROTAGONIST_TYPES = [
  { value: "male", label: "男性主角（独角戏）" },
  { value: "female", label: "女性主角（独角戏）" },
  { value: "dual", label: "双主角（男女双线 / 对手戏）" },
  { value: "ensemble", label: "群像戏（多线叙事）" },
];

const PERSONALITIES = [
  { value: "热血正义", label: "🔥 热血正义 — 积极、勇敢、有担当" },
  { value: "冷静智慧", label: "🧠 冷静智慧 — 理性、谋略、高智商" },
  { value: "温暖治愈", label: "🌸 温暖治愈 — 善良、温柔、有同理心" },
  { value: "高冷孤傲", label: "🗻 高冷孤傲 — 冷漠、独立、强大" },
  { value: "阴暗腹黑", label: "🌑 阴暗腹黑 — 心机、算计、复仇" },
  { value: "成长逆袭", label: "📈 成长逆袭 — 从弱到强、打脸升级" },
];

const CONFLICTS = [
  { value: "生死存亡", label: "⚡ 生死存亡 — 生存危机、逃出生天" },
  { value: "查明真相", label: "🔎 查明真相 — 寻找答案、揭露秘密" },
  { value: "爱情阻碍", label: "💔 爱情阻碍 — 追求真爱、克服阻碍" },
  { value: "复仇雪恨", label: "⚔️ 复仇雪恨 — 复仇计划、伸张正义" },
  { value: "权力争夺", label: "👑 权力争夺 — 竞争上位、资源争夺" },
  { value: "成长突破", label: "🌱 成长突破 — 自我突破、实现价值" },
  { value: "守护保护", label: "🛡️ 守护保护 — 守护重要的人或事" },
];

const DRIVES = [
  { value: "复仇", label: "为某人/某事而战" },
  { value: "爱情", label: "为所爱之人" },
  { value: "责任使命", label: "责任/使命 — 不得不做" },
  { value: "好奇心", label: "好奇心/求知欲 — 想知道真相" },
  { value: "生存", label: "活下去" },
  { value: "野心", label: "想要得到某样东西" },
];

const PERSPECTIVES = [
  { value: "first-person", label: "第一人称 — 沉浸式体验" },
  { value: "third-limited", label: "第三人称有限 — 跟随主角视角" },
  { value: "third-omniscient", label: "第三人称全知 — 上帝视角" },
  { value: "multi-pov", label: "多视角切换" },
];

const TONES = [
  { value: "紧张悬疑", label: "🎢 紧张悬疑" },
  { value: "温暖治愈", label: "🌸 温暖治愈" },
  { value: "幽默轻松", label: "😄 幽默轻松" },
  { value: "沉重深刻", label: "🏔️ 沉重深刻" },
  { value: "热血激昂", label: "🔥 热血激昂" },
];

const THEMES = [
  { value: "成长蜕变", label: "成长蜕变" },
  { value: "正义与邪恶", label: "正义与邪恶" },
  { value: "爱与牺牲", label: "爱与牺牲" },
  { value: "权力与欲望", label: "权力与欲望" },
  { value: "生存与尊严", label: "生存与尊严" },
  { value: "自由与束缚", label: "自由与束缚" },
];

const AUDIENCES = [
  { value: "大众向", label: "大众向 — 通俗易懂" },
  { value: "青年向", label: "青年向 — 紧跟潮流" },
  { value: "成熟向", label: "成熟向 — 有深度和灰度" },
];

const CHAPTER_COUNTS = [
  { value: "10", label: "10章 — 短篇" },
  { value: "15", label: "15章 — 中短篇" },
  { value: "20", label: "20章 — 中篇" },
  { value: "30", label: "30章 — 中长篇" },
  { value: "50", label: "50章 — 长篇" },
  { value: "custom", label: "自定义" },
];

const STEPS = [
  { id: "layer1", label: "核心定位", subtitle: "题材 · 主角 · 冲突" },
  { id: "layer2", label: "深度定制", subtitle: "世界观 · 视角 · 规格" },
  { id: "layer3", label: "书名确认", subtitle: "生成候选书名" },
];

// ── Types ──

interface WizardData {
  // Layer 1
  genre: string;
  genre_summary: string;
  protagonist_type: string;
  protagonist_occupation: string;
  protagonist_personality: string;
  protagonist_relationships: string;
  core_conflict: string;
  protagonist_drive: string;
  // Layer 2
  worldview: string;
  perspective: string;
  tone: string;
  core_theme: string;
  target_audience: string;
  style_references: string;
  total_chapters: number;
  min_words_per_chapter: number;
  // Layer 3
  title: string;
}

const DEFAULT_DATA: WizardData = {
  genre: "",
  genre_summary: "",
  protagonist_type: "",
  protagonist_occupation: "",
  protagonist_personality: "",
  protagonist_relationships: "",
  core_conflict: "",
  protagonist_drive: "",
  worldview: "",
  perspective: "",
  tone: "",
  core_theme: "",
  target_audience: "",
  style_references: "",
  total_chapters: 15,
  min_words_per_chapter: 3000,
  title: "",
};

// ── Main Component ──

export default function SetupPage() {
  const params = useParams();
  const router = useRouter();
  const projectId = params?.id as string;
  const isNew = projectId === "new";

  const [step, setStep] = useState(0);
  const [data, setData] = useState<WizardData>(DEFAULT_DATA);
  const [project, setProject] = useState<ProjectData | null>(null);
  const [titles, setTitles] = useState<string[]>([]);
  const [generatingTitles, setGeneratingTitles] = useState(false);
  const [saving, setSaving] = useState(false);

  // Load existing project data if editing
  useEffect(() => {
    if (!isNew) {
      api.getProject(parseInt(projectId)).then((p) => {
        setProject(p);
        setData({
          genre: p.genre || "",
          genre_summary: p.genre_summary || "",
          protagonist_type: p.protagonist_type || "",
          protagonist_occupation: p.protagonist_info
            ? JSON.parse(p.protagonist_info).occupation || ""
            : "",
          protagonist_personality: p.protagonist_info
            ? JSON.parse(p.protagonist_info).personality || ""
            : "",
          protagonist_relationships: p.protagonist_info
            ? JSON.parse(p.protagonist_info).relationships || ""
            : "",
          core_conflict: p.core_conflict || "",
          protagonist_drive: p.protagonist_drive || "",
          worldview: p.worldview || "",
          perspective: p.perspective || "",
          tone: p.tone || "",
          core_theme: p.core_theme || "",
          target_audience: p.target_audience || "",
          style_references: p.style_references || "",
          total_chapters: p.total_chapters || 15,
          min_words_per_chapter: p.min_words_per_chapter || 3000,
          title: p.title || "",
        });
      });
    }
  }, [isNew, projectId]);

  const update = (field: keyof WizardData, value: string | number | null) => {
    setData((prev) => ({ ...prev, [field]: value ?? "" }));
  };

  // ── Save / Create project ──

  const saveProject = async () => {
    setSaving(true);
    try {
      const payload = {
        title: data.title || "未命名小说",
        genre: data.genre,
        genre_summary: data.genre_summary || undefined,
        protagonist_type: data.protagonist_type || undefined,
        protagonist_info: JSON.stringify({
          occupation: data.protagonist_occupation || "",
          personality: data.protagonist_personality || "",
          relationships: data.protagonist_relationships || "",
        }),
        core_conflict: data.core_conflict || undefined,
        protagonist_drive: data.protagonist_drive || undefined,
        worldview: data.worldview || undefined,
        perspective: data.perspective || undefined,
        tone: data.tone || undefined,
        core_theme: data.core_theme || undefined,
        target_audience: data.target_audience || undefined,
        style_references: data.style_references || undefined,
        total_chapters: data.total_chapters,
        min_words_per_chapter: data.min_words_per_chapter,
      };

      let result: ProjectData;
      if (isNew) {
        result = await api.createProject(payload);
      } else {
        result = await api.updateProject(parseInt(projectId), payload);
      }

      router.push(`/novel/${result.id}/workspace`);
    } catch (err) {
      console.error("Save failed:", err);
    } finally {
      setSaving(false);
    }
  };

  // ── Generate titles ──

  const generateTitles = async () => {
    setGeneratingTitles(true);
    try {
      const result = await api.generateTitles({
        genre: data.genre,
        genre_summary: data.genre_summary,
        protagonist_info: `${data.protagonist_personality} ${data.protagonist_occupation}`,
        core_conflict: data.core_conflict,
      });
      setTitles(result.titles);
    } catch (err) {
      console.error("Title generation failed:", err);
    } finally {
      setGeneratingTitles(false);
    }
  };

  // ── Progress ──

  const layer1Complete = data.genre && data.protagonist_type && data.core_conflict;

  const canProceed = useMemo(() => {
    if (step === 0) return layer1Complete;
    return true; // Layers 2 and 3 are optional
  }, [step, layer1Complete]);

  return (
    <div className="container mx-auto px-4 py-8 max-w-3xl">
      {/* Step Indicator */}
      <div className="mb-8">
        <div className="flex items-center justify-center gap-2 mb-6">
          {STEPS.map((s, i) => (
            <div key={s.id} className="flex items-center gap-2">
              <button
                onClick={() => setStep(i)}
                className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors ${
                  i === step
                    ? "bg-primary text-primary-foreground"
                    : i < step
                    ? "bg-secondary text-secondary-foreground"
                    : "bg-muted text-muted-foreground"
                }`}
              >
                <span
                  className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold ${
                    i === step
                      ? "bg-primary-foreground text-primary"
                      : "bg-muted-foreground/20"
                  }`}
                >
                  {i + 1}
                </span>
                <div className="text-left hidden sm:block">
                  <div className="font-medium">{s.label}</div>
                  <div className="text-xs opacity-70">{s.subtitle}</div>
                </div>
              </button>
              {i < STEPS.length - 1 && <div className="w-8 h-px bg-border" />}
            </div>
          ))}
        </div>
      </div>

      {/* Step 0: Layer 1 — Core Identity */}
      {step === 0 && (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Badge variant="default">必填</Badge>
                Q1：题材与创意概要
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-2 gap-2">
                {GENRES.map((g) => (
                  <button
                    key={g.value}
                    onClick={() => update("genre", g.value)}
                    className={`text-left p-3 rounded-lg border-2 transition-colors ${
                      data.genre === g.value
                        ? "border-primary bg-primary/5"
                        : "border-border hover:border-primary/50"
                    }`}
                  >
                    <div className="font-medium text-sm">{g.label}</div>
                    <div className="text-xs text-muted-foreground">{g.desc}</div>
                  </button>
                ))}
              </div>
              <div>
                <Label>创意概要（自由描述你的故事想法）</Label>
                <Textarea
                  placeholder="例如：一位退役刑警在追查连环失踪案时，发现每一起失踪都与他七年前办过的案件有关..."
                  value={data.genre_summary}
                  onChange={(e) => update("genre_summary", e.target.value)}
                  rows={3}
                  className="mt-1"
                />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Badge variant="default">必填</Badge>
                Q2：主角与关系网络
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <Label>主角设定</Label>
                <Select
                  value={data.protagonist_type}
                  onValueChange={(v) => update("protagonist_type", v)}
                >
                  <SelectTrigger className="mt-1">
                    <SelectValue placeholder="选择主角类型..." />
                  </SelectTrigger>
                  <SelectContent>
                    {PROTAGONIST_TYPES.map((p) => (
                      <SelectItem key={p.value} value={p.value}>
                        {p.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>职业 / 身份</Label>
                <Input
                  placeholder="例如：退役刑警、穿越者、修仙弟子..."
                  value={data.protagonist_occupation}
                  onChange={(e) =>
                    update("protagonist_occupation", e.target.value)
                  }
                  className="mt-1"
                />
              </div>
              <div>
                <Label>核心性格</Label>
                <Select
                  value={data.protagonist_personality}
                  onValueChange={(v) =>
                    update("protagonist_personality", v)
                  }
                >
                  <SelectTrigger className="mt-1">
                    <SelectValue placeholder="选择主角性格..." />
                  </SelectTrigger>
                  <SelectContent>
                    {PERSONALITIES.map((p) => (
                      <SelectItem key={p.value} value={p.value}>
                        {p.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>关系网络（可选）</Label>
                <Textarea
                  placeholder="有没有已经想好的关键配角？对手、盟友、恋人？"
                  value={data.protagonist_relationships}
                  onChange={(e) =>
                    update("protagonist_relationships", e.target.value)
                  }
                  rows={2}
                  className="mt-1"
                />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Badge variant="default">必填</Badge>
                Q3：核心冲突与驱动力
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <Label>核心冲突</Label>
                <Select
                  value={data.core_conflict}
                  onValueChange={(v) => update("core_conflict", v)}
                >
                  <SelectTrigger className="mt-1">
                    <SelectValue placeholder="选择核心冲突..." />
                  </SelectTrigger>
                  <SelectContent>
                    {CONFLICTS.map((c) => (
                      <SelectItem key={c.value} value={c.value}>
                        {c.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>主角的内在驱动力</Label>
                <Select
                  value={data.protagonist_drive}
                  onValueChange={(v) => update("protagonist_drive", v)}
                >
                  <SelectTrigger className="mt-1">
                    <SelectValue placeholder="是什么推动主角不断向前？" />
                  </SelectTrigger>
                  <SelectContent>
                    {DRIVES.map((d) => (
                      <SelectItem key={d.value} value={d.value}>
                        {d.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </CardContent>
          </Card>

          {/* Summary */}
          {layer1Complete && (
            <Card className="bg-secondary/30">
              <CardContent className="py-4">
                <h3 className="font-semibold mb-2">📋 已收集信息</h3>
                <div className="text-sm space-y-1 text-muted-foreground">
                  <div>📖 题材：{data.genre}</div>
                  {data.genre_summary && (
                    <div>💡 概要：{data.genre_summary}</div>
                  )}
                  <div>
                    🧑 主角：{PROTAGONIST_TYPES.find((p) => p.value === data.protagonist_type)?.label} |
                    {data.protagonist_occupation || "未指定"} |
                    {data.protagonist_personality || "未指定"}
                  </div>
                  <div>
                    💥 冲突：{data.core_conflict} | 驱动力：{data.protagonist_drive || "未指定"}
                  </div>
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {/* Step 1: Layer 2 — Deep Customization */}
      {step === 1 && (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Badge variant="secondary">可选</Badge>
                Q4：世界观与背景设定
              </CardTitle>
            </CardHeader>
            <CardContent>
              <Label>描述故事发生的世界（对于奇幻/科幻/历史题材强烈建议填写）</Label>
              <Textarea
                placeholder="例如：故事发生在近未来的赛博朋克都市，人类与AI共存，但一场病毒让AI开始产生自我意识..."
                value={data.worldview}
                onChange={(e) => update("worldview", e.target.value)}
                rows={4}
                className="mt-1"
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Badge variant="secondary">可选</Badge>
                Q5：叙事视角与基调
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <Label>叙事视角</Label>
                <Select
                  value={data.perspective}
                  onValueChange={(v) => update("perspective", v)}
                >
                  <SelectTrigger className="mt-1">
                    <SelectValue placeholder="选择叙事视角..." />
                  </SelectTrigger>
                  <SelectContent>
                    {PERSPECTIVES.map((p) => (
                      <SelectItem key={p.value} value={p.value}>
                        {p.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>文字基调</Label>
                <Select
                  value={data.tone}
                  onValueChange={(v) => update("tone", v)}
                >
                  <SelectTrigger className="mt-1">
                    <SelectValue placeholder="选择文字基调..." />
                  </SelectTrigger>
                  <SelectContent>
                    {TONES.map((t) => (
                      <SelectItem key={t.value} value={t.value}>
                        {t.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Badge variant="secondary">可选</Badge>
                Q6-Q8：核心主题 · 读者定位 · 规格
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <Label>核心主题</Label>
                <Select
                  value={data.core_theme}
                  onValueChange={(v) => update("core_theme", v)}
                >
                  <SelectTrigger className="mt-1">
                    <SelectValue placeholder="选择核心主题..." />
                  </SelectTrigger>
                  <SelectContent>
                    {THEMES.map((t) => (
                      <SelectItem key={t.value} value={t.value}>
                        {t.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>目标读者</Label>
                <Select
                  value={data.target_audience}
                  onValueChange={(v) => update("target_audience", v)}
                >
                  <SelectTrigger className="mt-1">
                    <SelectValue placeholder="选择目标读者..." />
                  </SelectTrigger>
                  <SelectContent>
                    {AUDIENCES.map((a) => (
                      <SelectItem key={a.value} value={a.value}>
                        {a.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>风格参考（可选 — 喜欢的作家或作品）</Label>
                <Input
                  placeholder="例如：金庸、刘慈欣、东野圭吾..."
                  value={data.style_references}
                  onChange={(e) => update("style_references", e.target.value)}
                  className="mt-1"
                />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label>章节数量</Label>
                  <Select
                    value={String(data.total_chapters)}
                    onValueChange={(v) =>
                      update(
                        "total_chapters",
                        v === "custom" ? 30 : parseInt(v || "15"),
                      )
                    }
                  >
                    <SelectTrigger className="mt-1">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {CHAPTER_COUNTS.map((c) => (
                        <SelectItem key={c.value} value={c.value}>
                          {c.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <Label>每章最低字数</Label>
                  <Select
                    value={String(data.min_words_per_chapter)}
                    onValueChange={(v) =>
                      update("min_words_per_chapter", parseInt(v || "3000"))
                    }
                  >
                    <SelectTrigger className="mt-1">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="2000">2000字 — 精简</SelectItem>
                      <SelectItem value="3000">3000字 — 标准</SelectItem>
                      <SelectItem value="4000">4000字 — 充实</SelectItem>
                      <SelectItem value="5000">5000字 — 详尽</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Step 2: Layer 3 — Title */}
      {step === 2 && (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>📝 确认书名</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <Label>书名</Label>
                <Input
                  placeholder="输入书名，或点击下方生成候选..."
                  value={data.title}
                  onChange={(e) => update("title", e.target.value)}
                  className="mt-1 text-lg"
                />
              </div>

              <div>
                <Button
                  variant="outline"
                  onClick={generateTitles}
                  disabled={generatingTitles || !data.genre}
                  className="w-full"
                >
                  {generatingTitles ? "🤖 AI 正在生成..." : "🤖 AI 生成候选书名"}
                </Button>
              </div>

              {titles.length > 0 && (
                <div className="grid gap-2">
                  {titles.map((title, i) => (
                    <button
                      key={i}
                      onClick={() => update("title", title)}
                      className={`text-left p-3 rounded-lg border-2 transition-colors ${
                        data.title === title
                          ? "border-primary bg-primary/5"
                          : "border-border hover:border-primary/50"
                      }`}
                    >
                      {title}
                    </button>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Final Summary */}
          <Card className="bg-secondary/30">
            <CardContent className="py-4">
              <h3 className="font-semibold mb-3">📋 创作配置总览</h3>
              <div className="grid grid-cols-2 gap-2 text-sm text-muted-foreground">
                <div>📖 题材：{data.genre}</div>
                <div>✍️ 章节：{data.total_chapters}章 × {data.min_words_per_chapter}字</div>
                <div>🧑 主角：{data.protagonist_occupation || "未指定"}</div>
                <div>💥 冲突：{data.core_conflict}</div>
                {data.perspective && <div>👁️ 视角：{data.perspective}</div>}
                {data.tone && <div>🎭 基调：{data.tone}</div>}
                {data.core_theme && <div>💡 主题：{data.core_theme}</div>}
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Navigation Buttons */}
      <div className="flex justify-between mt-8">
        <Button
          variant="outline"
          onClick={() => setStep((s) => Math.max(0, s - 1))}
          disabled={step === 0}
        >
          ← 上一步
        </Button>

        <div className="flex gap-2">
          {step < 2 && (
            <>
              {step > 0 && (
                <Button variant="ghost" onClick={() => setStep(2)}>
                  跳到最后
                </Button>
              )}
              <Button
                onClick={() => setStep((s) => Math.min(2, s + 1))}
                disabled={!canProceed}
              >
                下一步 →
              </Button>
            </>
          )}

          {step === 2 && (
            <Button onClick={saveProject} disabled={saving} size="lg">
              {saving
                ? "保存中..."
                : isNew
                ? "🎉 创建项目，开始写作！"
                : "💾 保存修改"}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

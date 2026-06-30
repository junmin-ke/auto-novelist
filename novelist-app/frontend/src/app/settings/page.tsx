"use client";

import { useEffect, useState } from "react";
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
import { Separator } from "@/components/ui/separator";
import { api } from "@/lib/api";

export default function SettingsPage() {
  const [prefs, setPrefs] = useState<Record<string, unknown>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api
      .getPreferences()
      .then(setPrefs)
      .catch(() => setPrefs({}))
      .finally(() => setLoading(false));
  }, []);

  const updatePref = (key: string, value: unknown) => {
    setPrefs((prev) => ({ ...prev, [key]: value }));
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await api.updatePreferences(prefs);
    } catch (err) {
      console.error("Save preferences failed:", err);
    } finally {
      setSaving(false);
    }
  };

  const prefArray = (key: string): string[] => {
    const val = prefs[key];
    return Array.isArray(val) ? val : [];
  };

  const prefStr = (key: string): string => {
    const val = prefs[key];
    return typeof val === "string" ? val : "";
  };

  const prefNum = (key: string, fallback: number): number => {
    const val = prefs[key];
    return typeof val === "number" ? val : fallback;
  };

  if (loading) {
    return (
      <div className="container mx-auto px-4 py-12 text-center text-muted-foreground max-w-2xl">
        加载中...
      </div>
    );
  }

  return (
    <div className="container mx-auto px-4 py-8 max-w-2xl">
      <h1 className="text-2xl font-bold mb-6">设置</h1>

      <div className="space-y-6">
        {/* Preferences */}
        <Card>
          <CardHeader>
            <CardTitle>创作偏好</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div>
              <Label>偏好的题材</Label>
              <Input
                placeholder="用逗号分隔，例如：悬疑推理, 科幻未来"
                value={prefArray("favorite_genres").join(", ")}
                onChange={(e) =>
                  updatePref(
                    "favorite_genres",
                    e.target.value
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean),
                  )
                }
              />
              <p className="text-xs text-muted-foreground mt-1">
                下次创建新项目时，偏好题材将优先显示
              </p>
            </div>

            <div>
              <Label>偏好的主角类型</Label>
              <Select
                value={prefStr("preferred_protagonist")}
                onValueChange={(v) => updatePref("preferred_protagonist", v)}
              >
                <SelectTrigger>
                  <SelectValue placeholder="无偏好" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="male">男性主角</SelectItem>
                  <SelectItem value="female">女性主角</SelectItem>
                  <SelectItem value="dual">双主角</SelectItem>
                  <SelectItem value="ensemble">群像戏</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div>
              <Label>偏好的叙事视角</Label>
              <Select
                value={prefStr("preferred_perspective")}
                onValueChange={(v) => updatePref("preferred_perspective", v)}
              >
                <SelectTrigger>
                  <SelectValue placeholder="无偏好" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="first-person">第一人称</SelectItem>
                  <SelectItem value="third-limited">第三人称有限</SelectItem>
                  <SelectItem value="third-omniscient">第三人称全知</SelectItem>
                  <SelectItem value="multi-pov">多视角切换</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div>
              <Label>偏好的文字基调</Label>
              <Select
                value={prefStr("preferred_tone")}
                onValueChange={(v) => updatePref("preferred_tone", v)}
              >
                <SelectTrigger>
                  <SelectValue placeholder="无偏好" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="紧张悬疑">紧张悬疑</SelectItem>
                  <SelectItem value="温暖治愈">温暖治愈</SelectItem>
                  <SelectItem value="幽默轻松">幽默轻松</SelectItem>
                  <SelectItem value="沉重深刻">沉重深刻</SelectItem>
                  <SelectItem value="热血激昂">热血激昂</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div>
              <Label>默认章节数</Label>
              <Select
                value={String(prefNum("typical_chapter_count", 15))}
                onValueChange={(v) =>
                  updatePref("typical_chapter_count", parseInt(v || "15"))
                }
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="10">10章 — 短篇</SelectItem>
                  <SelectItem value="15">15章 — 中短篇</SelectItem>
                  <SelectItem value="20">20章 — 中篇</SelectItem>
                  <SelectItem value="30">30章 — 中长篇</SelectItem>
                  <SelectItem value="50">50章 — 长篇</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </CardContent>
        </Card>

        {/* API Key */}
        <Card>
          <CardHeader>
            <CardTitle>API 配置</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div>
              <Label>Anthropic API Key</Label>
              <Input
                type="password"
                placeholder="sk-ant-..."
                value={prefStr("api_key")}
                onChange={(e) => updatePref("api_key", e.target.value)}
              />
              <p className="text-xs text-muted-foreground mt-1">
                你的 API Key 只存储在本地，不会上传到任何服务器。
                获取 Key：console.anthropic.com
              </p>
            </div>

            <div>
              <Label>后端地址</Label>
              <Input
                placeholder="http://localhost:8000"
                value={prefStr("api_url")}
                onChange={(e) => updatePref("api_url", e.target.value)}
              />
            </div>
          </CardContent>
        </Card>

        <Button onClick={handleSave} disabled={saving} className="w-full">
          {saving ? "保存中..." : "💾 保存设置"}
        </Button>
      </div>
    </div>
  );
}

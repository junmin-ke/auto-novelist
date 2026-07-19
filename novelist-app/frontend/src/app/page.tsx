"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api, ProjectListItem } from "@/lib/api";

const STATUS_LABELS: Record<string, string> = {
  setup: "📋 设置中",
  planning: "📝 规划中",
  in_progress: "✍️ 创作中",
  validating: "🔍 校验中",
  completed: "✅ 已完成",
};

export default function DashboardPage() {
  const router = useRouter();
  const [projects, setProjects] = useState<ProjectListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listProjects()
      .then(setProjects)
      .catch((err) => {
        console.error(err);
        setLoadError(err instanceof Error ? err.message : "加载项目失败");
      })
      .finally(() => setLoading(false));
  }, []);

  const handleCreate = () => {
    router.push("/novel/new/setup");
  };

  const handleContinue = (project: ProjectListItem) => {
    if (project.status === "setup" || project.status === "planning") {
      router.push(`/novel/${project.id}/setup`);
    } else {
      router.push(`/novel/${project.id}/workspace`);
    }
  };

  const handleDelete = async (id: number) => {
    if (!confirm("确定要删除这个项目吗？此操作不可撤销。")) return;
    await api.deleteProject(id);
    setProjects((prev) => prev.filter((p) => p.id !== id));
  };

  if (loading) {
    return (
      <div className="container mx-auto px-4 py-12 text-center text-muted-foreground max-w-7xl">
        加载中...
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="container mx-auto px-4 py-12 text-center max-w-2xl">
        <h1 className="text-xl font-semibold mb-3">项目加载失败</h1>
        <p className="text-sm text-muted-foreground mb-6">{loadError}</p>
        <Button onClick={() => window.location.reload()}>重试</Button>
      </div>
    );
  }

  return (
    <div className="container mx-auto px-4 py-8 max-w-7xl">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">我的小说项目</h1>
          <p className="text-muted-foreground mt-1">继续创作或开始新故事</p>
        </div>
        <Button size="lg" onClick={handleCreate}>
          ✨ 创建新小说
        </Button>
      </div>

      {projects.length === 0 ? (
        <Card className="border-dashed">
          <CardContent className="flex flex-col items-center justify-center py-16">
            <div className="text-6xl mb-4">📖</div>
            <h2 className="text-xl font-semibold mb-2">还没有任何项目</h2>
            <p className="text-muted-foreground mb-6">
              点击上方按钮，开始你的第一部小说吧
            </p>
            <Button onClick={handleCreate}>开始创作</Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {projects.map((project) => (
            <Card
              key={project.id}
              className="cursor-pointer hover:shadow-md transition-shadow group"
              onClick={() => handleContinue(project)}
            >
              <CardHeader className="pb-2">
                <div className="flex items-start justify-between">
                  <CardTitle className="text-lg line-clamp-1">
                    {project.title}
                  </CardTitle>
                  <Badge variant="secondary" className="text-xs ml-2 shrink-0">
                    {STATUS_LABELS[project.status] || project.status}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent>
                <div className="text-sm text-muted-foreground space-y-1">
                  {project.genre && <div>📌 {project.genre}</div>}
                  <div>
                    📊 进度：{project.completed_chapters}/{project.total_chapters}{" "}
                    章
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="flex-1 h-1.5 bg-secondary rounded-full overflow-hidden">
                      <div
                        className="h-full bg-primary rounded-full transition-all"
                        style={{
                          width: `${project.total_chapters ? (project.completed_chapters / project.total_chapters) * 100 : 0}%`,
                        }}
                      />
                    </div>
                    <span className="text-xs">
                      {project.total_chapters
                        ? Math.round(
                            (project.completed_chapters /
                              project.total_chapters) *
                              100,
                          )
                        : 0}
                      %
                    </span>
                  </div>
                </div>
                <div className="flex gap-2 mt-3">
                  <Button
                    variant="outline"
                    size="sm"
                    className="flex-1"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleContinue(project);
                    }}
                  >
                    {project.status === "completed" ? "查看" : "继续"}
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="text-destructive hover:text-destructive"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDelete(project.id);
                    }}
                  >
                    删除
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

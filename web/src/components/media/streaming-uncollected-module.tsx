import {
  ActionIcon,
  AspectRatio,
  Box,
  Button,
  Card,
  Collapse,
  Group,
  Image,
  Pagination,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { IconFilter, IconRefresh, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { notifications } from "@mantine/notifications";
import { apiFetch } from "@/lib/api-token";
import { proxyImageUrl } from "@/lib/utils";
import { getPosterGridMinCardWidth } from "@/components/media/poster-grid";
import { useUIStore } from "@/stores/ui";
import { UncollectedFilterChip } from "@/components/media/uncollected-filter-chip";

type BuildResult = {
  matched: number;
  added: number;
  updated: number;
  already_in_list: number;
  already_collected: number;
  unavailable: number;
  build_mode: "incremental" | "full";
};

type Performer = {
  name: string;
  gender: "female" | "transgender_female" | "male" | "unknown";
  actor_id: number | null;
};

type StreamingScene = {
  id: number;
  number: string;
  source: "10musume" | "1pondo" | "pacopacomama" | "caribbeancom" | "heyzo";
  delivery_date: string;
  performers: Performer[];
  poster_url: string | null;
  created_at: string;
};

type SceneList = {
  items: StreamingScene[];
  total: number;
  page: number;
  per_page: number;
};

type Facets = {
  performers: string[];
  sources: string[];
};

function showBuildFailure(error: unknown) {
  const reason = error instanceof Error && error.message.trim() ? error.message : "未知原因";
  notifications.show({ color: "red", message: `建档失败：${reason}` });
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(url, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? response.statusText);
  }
  return (await response.json()) as T;
}

async function deleteUncollectedRecords(
  scope: "page" | "all",
  currentPageKeys: { source: StreamingScene["source"]; number: string }[],
): Promise<number> {
  let keys = currentPageKeys;
  if (scope === "all") {
    const first = await request<SceneList>("/api/uncollected-streaming?page=1&per_page=30");
    const items = [...first.items];
    const totalPages = Math.ceil(first.total / first.per_page);
    for (let currentPage = 2; currentPage <= totalPages; currentPage += 1) {
      const next = await request<SceneList>(
        "/api/uncollected-streaming?page=" + currentPage + "&per_page=30",
      );
      items.push(...next.items);
    }
    keys = items.map(({ source, number }) => ({ source, number }));
  }
  for (const { source, number } of keys) {
    await request(`/api/uncollected-streaming/${source}/${encodeURIComponent(number)}`, {
      method: "DELETE",
    });
  }
  return keys.length;
}

const SOURCE_LABELS: Record<StreamingScene["source"], string> = {
  "10musume": "10musume",
  "1pondo": "1pondo",
  pacopacomama: "Pacopacomama",
  caribbeancom: "Caribbeancom",
  heyzo: "HEYZO",
};

function StreamingSceneCard({ scene, onDelete }: { scene: StreamingScene; onDelete: () => void }) {
  const image = scene.poster_url ? (proxyImageUrl(scene.poster_url) ?? scene.poster_url) : null;
  return (
    <Card withBorder padding={0} radius="md" style={{ position: "relative", overflow: "hidden" }}>
      <Box pos="relative">
        <AspectRatio ratio={1.5}>
          {image ? (
            <Image
              src={image}
              alt={scene.number}
              w="100%"
              h="100%"
              fit="cover"
              style={{ display: "block" }}
            />
          ) : (
            <Box
              bg="var(--mantine-color-default-hover)"
              style={{ display: "grid", placeItems: "center" }}
            >
              <Text size="xs" c="dimmed">
                暂无封面
              </Text>
            </Box>
          )}
        </AspectRatio>
        <Tooltip label="从未收录名单移除">
          <ActionIcon
            color="red"
            variant="filled"
            size="sm"
            aria-label="移除记录"
            onClick={onDelete}
            style={{ position: "absolute", right: 8, bottom: 8, zIndex: 1 }}
          >
            <IconTrash size={15} />
          </ActionIcon>
        </Tooltip>
      </Box>
      <Stack gap={5} p="sm">
        <Text fw={700} size="sm" lineClamp={1} title={scene.number}>
          番号：{scene.number}
        </Text>
        <Text size="xs" c="dimmed" lineClamp={1}>
          来源：{SOURCE_LABELS[scene.source]}
        </Text>
        <Text size="xs" c="dimmed" lineClamp={1}>
          配信日：{scene.delivery_date || "—"}
        </Text>
        <Text
          size="xs"
          c="dimmed"
          lineClamp={2}
          title={scene.performers.map((item) => item.name).join("、")}
        >
          演员：{scene.performers.map((item) => item.name).join("、") || "—"}
        </Text>
      </Stack>
    </Card>
  );
}

export function StreamingUncollectedModule({ isActive }: { isActive: boolean }) {
  const coverCardSize = useUIStore((state) => state.cardSizes.metaCover);
  const minCardWidth = getPosterGridMinCardWidth(coverCardSize);
  const queryClient = useQueryClient();
  const [selectedSource, setSelectedSource] = useState<"10mu+1pon+paco" | "caribbeancom" | "heyzo">(
    "10mu+1pon+paco",
  );
  const [performerInput, setPerformerInput] = useState("");
  const [tagInput, setTagInput] = useState("");
  const [performerSearchInput, setPerformerSearchInput] = useState("");
  const [numberSearchInput, setNumberSearchInput] = useState("");
  const [searchFilters, setSearchFilters] = useState({ performer: "", number: "" });
  const [filterPanel, setFilterPanel] = useState({ isActive, open: false });
  if (filterPanel.isActive !== isActive) {
    setFilterPanel({ isActive, open: false });
  }
  const filtersOpen = filterPanel.open;
  const [sourceFilter, setSourceFilter] = useState<string[]>([]);
  const [performerFilter, setPerformerFilter] = useState<string[]>([]);
  const [page, setPage] = useState(1);

  const listQuery = useQuery({
    queryKey: ["uncollected-streaming-scenes", page, sourceFilter, performerFilter, searchFilters],
    enabled: true,
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), per_page: "30" });
      for (const source of sourceFilter) params.append("source", source);
      if (!searchFilters.performer) {
        for (const performer of performerFilter) params.append("performer", performer);
      }
      if (searchFilters.performer) params.set("performer", searchFilters.performer);
      if (searchFilters.number) params.set("query", searchFilters.number);
      return request<SceneList>("/api/uncollected-streaming?" + params.toString());
    },
    refetchInterval: 30_000,
    refetchOnWindowFocus: "always",
  });

  const facetsQuery = useQuery({
    queryKey: ["uncollected-streaming-scene-facets"],
    enabled: true,
    queryFn: () => request<Facets>("/api/uncollected-streaming/facets"),
    refetchInterval: 30_000,
    refetchOnWindowFocus: "always",
  });

  const buildMutation = useMutation({
    mutationFn: (buildMode: "incremental" | "full") =>
      request<BuildResult>("/api/uncollected-streaming/build", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          performer: performerInput.trim(),
          tag: tagInput.trim(),
          source: selectedSource,
          build_mode: buildMode,
        }),
      }),
    onSuccess: (result, buildMode) => {
      useUIStore.getState().setLastUncollectedBuildResult({
        module: "streaming",
        mode: buildMode,
        matched: result.matched,
        collected: result.already_collected,
        listed: result.already_in_list,
        unavailable: result.unavailable,
        added: result.added,
        completedAt: new Date().toISOString(),
      });
      notifications.show({
        color: "green",
        title: "建档完成",
        message: `${buildMode === "full" ? "完整建档" : "增量建档"}：匹配 ${result.matched} 条，新增 ${result.added} 条，更新 ${result.updated} 条，已在列表 ${result.already_in_list} 条，已收录 ${result.already_collected} 条，未获取封面/未写入 ${result.unavailable} 条`,
      });
      setPage(1);
      void queryClient.invalidateQueries({ queryKey: ["uncollected-scene-status"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scene-facets"] });
    },
    onError: (error) => showBuildFailure(error),
  });

  const deleteMutation = useMutation({
    mutationFn: ({ source, number }: { source: StreamingScene["source"]; number: string }) =>
      request<{ deleted: boolean }>(
        `/api/uncollected-streaming/${source}/${encodeURIComponent(number)}`,
        { method: "DELETE" },
      ),
    onSuccess: () => {
      notifications.show({ message: "已从未收录名单移除", color: "blue" });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scene-facets"] });
    },
    onError: (error) => notifications.show({ message: error.message, color: "red" }),
  });

  const listDeleteMutation = useMutation({
    mutationFn: ({
      scope,
      keys,
    }: {
      scope: "page" | "all";
      keys: { source: StreamingScene["source"]; number: string }[];
    }) => deleteUncollectedRecords(scope, keys),
    onSuccess: (count, variables) => {
      notifications.show({
        message:
          variables.scope === "page"
            ? `已删除当前页 ${count} 条作品`
            : `已清空当前模式，共删除 ${count} 条作品`,
        color: "blue",
      });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scene-facets"] });
    },
    onError: (error) => {
      notifications.show({ message: error.message, color: "red" });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scene-facets"] });
    },
  });

  function deleteCurrentPage() {
    const keys = (list?.items ?? []).map(({ source, number }) => ({ source, number }));
    if (keys.length === 0) return;
    if (window.confirm("是否删除当前页面的全部作品？")) {
      listDeleteMutation.mutate({ scope: "page", keys });
    }
  }

  function clearAllScenes() {
    if (window.confirm("是否清空当前模式下的全部作品？")) {
      listDeleteMutation.mutate({ scope: "all", keys: [] });
    }
  }

  const refreshMutation = useMutation({
    mutationFn: () =>
      request<{ deleted: number }>("/api/uncollected-streaming/refresh", { method: "POST" }),
    onSuccess: (result) => {
      notifications.show({
        message: `已清理 ${result.deleted} 条已收录档案`,
        color: "blue",
      });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scene-facets"] });
    },
    onError: (error) => notifications.show({ message: error.message, color: "red" }),
  });

  const list = listQuery.data;
  const totalPages = Math.max(1, Math.ceil((list?.total ?? 0) / 30));

  return (
    <Stack gap="md">
      <Title order={2}>建档检索</Title>
      <Card withBorder radius="md" padding="md">
        <Stack gap="sm">
          <Group grow align="end" wrap="wrap">
            <Select
              label="刮削源"
              data={[
                { value: "10mu+1pon+paco", label: "10mu+1pon+paco" },
                { value: "caribbeancom", label: "Caribbeancom" },
                { value: "heyzo", label: "HEYZO" },
              ]}
              value={selectedSource}
              onChange={(value) => {
                if (value) {
                  setSelectedSource(value as "10mu+1pon+paco" | "caribbeancom" | "heyzo");
                }
              }}
              allowDeselect={false}
            />
            <TextInput
              label="演员"
              placeholder="输入演员名称"
              value={performerInput}
              disabled={Boolean(tagInput.trim())}
              onChange={(event) => setPerformerInput(event.currentTarget.value)}
            />
            <TextInput
              label="TAG"
              placeholder="输入 TAG"
              value={tagInput}
              disabled={Boolean(performerInput.trim())}
              onChange={(event) => setTagInput(event.currentTarget.value)}
            />
          </Group>
          <Group justify="flex-end">
            <Button
              variant="default"
              loading={buildMutation.isPending}
              disabled={Boolean(performerInput.trim()) === Boolean(tagInput.trim())}
              onClick={() => buildMutation.mutate("incremental")}
            >
              增量建档
            </Button>
            <Button
              loading={buildMutation.isPending}
              disabled={Boolean(performerInput.trim()) === Boolean(tagInput.trim())}
              onClick={() => buildMutation.mutate("full")}
            >
              完整建档
            </Button>
          </Group>
        </Stack>
      </Card>

      <Stack gap="sm">
        <Group justify="space-between" align="center">
          <Box>
            <Title order={4}>未收录名单</Title>
            <Text size="xs" c="dimmed">
              当前显示 {list?.items.length ?? 0} / 全部 {list?.total ?? 0} 条
            </Text>
          </Box>
          <Button
            size="sm"
            variant="default"
            leftSection={<IconRefresh size={15} />}
            loading={refreshMutation.isPending}
            onClick={() => refreshMutation.mutate()}
          >
            刷新并清理已收录
          </Button>
        </Group>
        <Group justify="space-between" align="end" gap="sm" wrap="wrap">
          <Group gap="xs" align="end" wrap="wrap">
            <TextInput
              size="sm"
              label="番号"
              placeholder="输入番号或前缀"
              value={numberSearchInput}
              onChange={(event) => setNumberSearchInput(event.currentTarget.value)}
            />
            <TextInput
              size="sm"
              label="演员"
              placeholder="输入演员完整名称"
              value={performerSearchInput}
              onChange={(event) => setPerformerSearchInput(event.currentTarget.value)}
            />
            <Button
              size="sm"
              onClick={() => {
                setSearchFilters({
                  performer: performerSearchInput.trim(),
                  number: numberSearchInput.trim(),
                });
                setPage(1);
              }}
            >
              搜索
            </Button>
            <Button
              size="sm"
              variant="default"
              onClick={() => {
                setNumberSearchInput("");
                setPerformerSearchInput("");
                setSearchFilters({ performer: "", number: "" });
                setPage(1);
              }}
            >
              清空检索
            </Button>
            <ActionIcon
              size="lg"
              variant={filtersOpen ? "light" : "default"}
              color={filtersOpen ? "blue" : "gray"}
              aria-label={filtersOpen ? "收起筛选" : "展开筛选"}
              onClick={() => setFilterPanel((current) => ({ ...current, open: !current.open }))}
            >
              <IconFilter size={18} />
            </ActionIcon>
          </Group>
          <Group gap="xs" align="end">
            <Button
              size="sm"
              color="red"
              variant="outline"
              loading={listDeleteMutation.isPending}
              disabled={listDeleteMutation.isPending || (list?.items.length ?? 0) === 0}
              onClick={deleteCurrentPage}
            >
              删除
            </Button>
            <Button
              size="sm"
              color="red"
              variant="outline"
              loading={listDeleteMutation.isPending}
              disabled={listDeleteMutation.isPending}
              onClick={clearAllScenes}
            >
              清空
            </Button>
          </Group>
        </Group>

        <Collapse expanded={filtersOpen}>
          <Group gap="sm" align="end" wrap="wrap">
            <Select
              label="来源筛选"
              placeholder="全部来源"
              data={["10musume", "1pondo", "pacopacomama", "caribbeancom", "heyzo"].map(
                (value) => ({
                  value,
                  label: SOURCE_LABELS[value as StreamingScene["source"]],
                  disabled: sourceFilter.includes(value),
                }),
              )}
              value={null}
              onChange={(value) => {
                if (value && !sourceFilter.includes(value)) {
                  setSourceFilter((current) => [...current, value]);
                  setPage(1);
                }
              }}
              w={220}
            />
            <Select
              label="演员筛选"
              placeholder="全部演员"
              searchable
              data={(facetsQuery.data?.performers ?? []).map((name) => ({
                value: name,
                label: name,
                disabled: performerFilter.includes(name),
              }))}
              value={null}
              onChange={(value) => {
                if (value && !performerFilter.includes(value)) {
                  setPerformerFilter((current) => [...current, value]);
                  setPage(1);
                }
              }}
              w={220}
            />
          </Group>
        </Collapse>
        {(sourceFilter.length > 0 || performerFilter.length > 0) && (
          <Group gap="xs" wrap="wrap">
            {sourceFilter.map((source) => (
              <UncollectedFilterChip
                key={source}
                kind="studio"
                label={`来源：${SOURCE_LABELS[source as StreamingScene["source"]]}`}
                onRemove={() => {
                  setSourceFilter((current) => current.filter((value) => value !== source));
                  setPage(1);
                }}
              />
            ))}
            {performerFilter.map((name) => (
              <UncollectedFilterChip
                key={name}
                kind="actor"
                label={`演员：${name}`}
                onRemove={() => {
                  setPerformerFilter((current) => current.filter((value) => value !== name));
                  setPage(1);
                }}
              />
            ))}
          </Group>
        )}
        {listQuery.isError && (
          <Text size="sm" c="red">
            {(listQuery.error as Error).message}
          </Text>
        )}
        {listQuery.isLoading ? (
          <Text size="sm" c="dimmed">
            加载中…
          </Text>
        ) : (list?.items.length ?? 0) === 0 ? (
          <Text size="sm" c="dimmed" ta="center" py="xl">
            暂无未收录影片
          </Text>
        ) : (
          <SimpleGrid
            cols={1}
            spacing="md"
            style={{
              gridTemplateColumns: `repeat(auto-fill, minmax(min(100%, ${minCardWidth}px), 1fr))`,
            }}
          >
            {list?.items.map((scene) => (
              <StreamingSceneCard
                key={scene.id}
                scene={scene}
                onDelete={() =>
                  deleteMutation.mutate({ source: scene.source, number: scene.number })
                }
              />
            ))}
          </SimpleGrid>
        )}
        {totalPages > 1 && (
          <Group justify="center">
            <Pagination total={totalPages} value={page} onChange={setPage} />
          </Group>
        )}
      </Stack>
    </Stack>
  );
}

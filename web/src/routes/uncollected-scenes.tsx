import {
  ActionIcon,
  AspectRatio,
  Badge,
  Box,
  Button,
  Card,
  Code,
  Collapse,
  Divider,
  Group,
  Image,
  Modal,
  Pagination,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
  Tooltip,
  UnstyledButton,
} from "@mantine/core";
import {
  IconChevronLeft,
  IconChevronRight,
  IconFilter,
  IconGenderFemale,
  IconGenderMale,
  IconGenderTransgender,
  IconInfoCircle,
  IconRefresh,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { type CSSProperties, useMemo, useState } from "react";
import { notifications } from "@mantine/notifications";
import { FacetBadge } from "@/components/media/facet-badge";
import { UncollectedFilterChip } from "@/components/media/uncollected-filter-chip";
import { getPosterGridMinCardWidth } from "@/components/media/poster-grid";
import { apiFetch } from "@/lib/api-token";
import { proxyImageUrl } from "@/lib/utils";
import { type UncollectedBuildModule, type UncollectedBuildResult, useUIStore } from "@/stores/ui";
import { StreamingUncollectedModule } from "@/components/media/streaming-uncollected-module";

export const Route = createFileRoute("/uncollected-scenes")({
  component: UncollectedScenesPage,
});

type ModuleKind = "japanese-censored" | "japanese-dvd" | "japanese-streaming" | "western";

type DemoScene = {
  id: string;
  number: string;
  actors: string[];
  actorIds?: Record<string, number>;
  actorGenders?: Record<string, "female" | "male" | "transgender_female" | "unknown">;
  studio?: string;
  source?: string;
  title?: string;
  date?: string;
};

type ModuleConfig = {
  kind: ModuleKind;
  title: string;
  sources: string[];
  poster: "portrait" | "landscape";
  scenes: DemoScene[];
};

const modules: ModuleConfig[] = [
  {
    kind: "japanese-censored",
    title: "有码",
    sources: ["DMM"],
    poster: "portrait",
    scenes: [
      { id: "c1", number: "IPX-612", actors: ["河北彩花", "楓カレン"] },
      { id: "c2", number: "SSIS-945", actors: ["三上悠亜"] },
      { id: "c3", number: "FSDSS-812", actors: ["石川澪", "八木奈々"] },
      { id: "c4", number: "IPZZ-044", actors: ["河北彩花"] },
      { id: "c5", number: "SONE-221", actors: ["楓カレン"] },
      { id: "c6", number: "MIDV-118", actors: ["石川澪", "三上悠亜"] },
    ],
  },
  {
    kind: "japanese-dvd",
    title: "无码DVD",
    sources: ["AVEntertainments"],
    poster: "portrait",
    scenes: [
      { id: "d1", number: "VENX-0421", actors: ["葵つかさ"] },
      { id: "d2", number: "JUQ-812", actors: ["相沢みなみ", "葵つかさ"] },
      { id: "d3", number: "DASS-119", actors: ["相沢みなみ"] },
      { id: "d4", number: "SSNI-998", actors: ["深田えいみ"] },
    ],
  },
  {
    kind: "japanese-streaming",
    title: "无码流媒体",
    sources: ["10mu+1pon+paco", "Caribbeancom", "Heyzo", "Tokyo-Hot"],
    poster: "landscape",
    scenes: [
      { id: "s1", number: "一本道-062426_001", source: "1pondo", actors: ["美咲かんな"] },
      {
        id: "s2",
        number: "加勒比-062526_002",
        source: "Caribbeancom",
        actors: ["小宵こなん", "美咲かんな"],
      },
      { id: "s3", number: "HEYZO-4128", source: "Heyzo", actors: ["小宵こなん"] },
      { id: "s4", number: "10MUSUME-240626_01", source: "10musume", actors: ["七ツ森りり"] },
    ],
  },
  {
    kind: "western",
    title: "欧美",
    sources: ["ThePornDB"],
    poster: "landscape",
    scenes: [
      {
        id: "w1",
        number: "TPDB-8f2a",
        title: "A New Chapter",
        studio: "Example Studio",
        date: "2026-11-18",
        actors: ["Alexis Crystal", "Mia Malkova"],
      },
      {
        id: "w2",
        number: "TPDB-91bc",
        title: "Private Session",
        studio: "Another Studio",
        date: "2026-10-02",
        actors: ["Emily Willis"],
      },
      {
        id: "w3",
        number: "TPDB-32de",
        title: "Late Arrival",
        studio: "Example Studio",
        date: "2026-09-14",
        actors: ["Mia Malkova"],
      },
      {
        id: "w4",
        number: "TPDB-77af",
        title: "After Hours",
        studio: "Studio North",
        date: "2026-08-21",
        actors: ["Alexis Crystal"],
      },
    ],
  },
];

function CoverPlaceholder({ kind, landscape }: { kind: ModuleKind; landscape: boolean }) {
  const label =
    kind === "japanese-censored"
      ? "有码封面示意"
      : kind === "japanese-dvd"
        ? "DVD 海报示意"
        : kind === "japanese-streaming"
          ? "流媒体封面示意"
          : "欧美封面示意";

  return (
    <Box
      h="100%"
      w="100%"
      style={{
        background:
          "linear-gradient(145deg, var(--mantine-color-dark-6), var(--mantine-color-dark-4))",
        display: "grid",
        placeItems: "center",
        color: "var(--mantine-color-gray-4)",
        borderRadius: "var(--mantine-radius-sm)",
        border: "1px solid var(--mantine-color-default-border)",
      }}
    >
      <Stack align="center" gap={4}>
        <Text size="xs" fw={700} c="gray.3">
          {landscape ? "COVER" : "POSTER"}
        </Text>
        <Text size="xs" c="gray.5">
          {label}
        </Text>
      </Stack>
    </Box>
  );
}

function demoActorGenderOrder(name: string, actorGenders: DemoScene["actorGenders"]): number {
  const gender = actorGenders?.[name] ?? "unknown";
  if (gender === "female") return 0;
  if (gender === "transgender_female") return 1;
  if (gender === "male") return 2;
  return 3;
}

function DemoSceneCard({
  scene,
  config,
  onDelete,
}: {
  scene: DemoScene;
  config: ModuleConfig;
  onDelete: () => void;
}) {
  const isWestern = config.kind === "western";
  const isStreaming = config.kind === "japanese-streaming";
  const actorsLabel = scene.actors.join("、");
  const visibleActors = scene.actors
    .toSorted(
      (a, b) =>
        demoActorGenderOrder(a, scene.actorGenders) - demoActorGenderOrder(b, scene.actorGenders),
    )
    .slice(0, config.poster === "landscape" ? 3 : 2);

  return (
    <Card withBorder padding="sm" radius="md">
      <Box pos="relative">
        <AspectRatio ratio={config.poster === "portrait" ? 0.72 : 1.5}>
          <CoverPlaceholder kind={config.kind} landscape={config.poster === "landscape"} />
        </AspectRatio>
        <Tooltip label="从当前模块名单移除（原型演示）">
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
      <Stack gap={5} mt="sm">
        {isWestern ? (
          <>
            <Text fw={600} size="sm" lineClamp={1} title={scene.title}>
              {scene.title}
            </Text>
            <Text size="xs" c="dimmed">
              日期：{scene.date}
            </Text>
            <Text size="xs" c="dimmed" lineClamp={1} title={scene.studio}>
              制作商：{scene.studio}
            </Text>
            <Text size="xs" c="dimmed" lineClamp={1} title={scene.number}>
              UUID：{scene.number}
            </Text>
          </>
        ) : (
          <>
            <Text fw={700} size="sm" lineClamp={1} title={scene.number}>
              {scene.number}
            </Text>
            {isStreaming && (
              <Text size="xs" c="dimmed" lineClamp={1} title={scene.source}>
                刮削源：{scene.source ?? "—"}
              </Text>
            )}
          </>
        )}
        <Box
          style={{
            display: "grid",
            gridTemplateColumns: `repeat(${config.poster === "landscape" ? 3 : 2}, minmax(0, 1fr))`,
            gap: 4,
            minWidth: 0,
          }}
        >
          {visibleActors.map((name) => {
            const gender = scene.actorGenders?.[name] ?? "unknown";
            const GenderIcon =
              gender === "female"
                ? IconGenderFemale
                : gender === "male"
                  ? IconGenderMale
                  : gender === "transgender_female"
                    ? IconGenderTransgender
                    : null;
            const genderColor =
              gender === "female"
                ? "var(--mantine-color-pink-5)"
                : gender === "male"
                  ? "var(--mantine-color-blue-5)"
                  : "var(--mantine-color-grape-6)";
            const actorId = scene.actorIds?.[name];
            const chip = (
              <>
                <Box
                  style={{
                    width: 12,
                    flex: "0 0 12px",
                    display: "flex",
                    justifyContent: "flex-start",
                  }}
                >
                  {GenderIcon && <GenderIcon size={12} color={genderColor} />}
                </Box>
                <Text size="xs" fw={500} c="grape" lineClamp={1} style={{ minWidth: 0, flex: 1 }}>
                  {name}
                </Text>
              </>
            );
            const chipStyle: CSSProperties = {
              minWidth: 0,
              width: "100%",
              height: 20,
              display: "flex",
              alignItems: "center",
              gap: 4,
              padding: "0 6px",
              borderRadius: 999,
              background: "var(--mantine-color-default-hover)",
              overflow: "hidden" as const,
              color: "inherit",
              textDecoration: "none",
              cursor: actorId ? "pointer" : "default",
            };
            return (
              <Tooltip key={name} label={name} openDelay={250}>
                {actorId ? (
                  <Link
                    to="/actors/$actorId"
                    params={{ actorId: String(actorId) }}
                    style={chipStyle}
                  >
                    {chip}
                  </Link>
                ) : (
                  <Box style={chipStyle}>{chip}</Box>
                )}
              </Tooltip>
            );
          })}
        </Box>
        {!isWestern && !isStreaming && actorsLabel === "" && (
          <Text size="xs" c="dimmed">
            —
          </Text>
        )}
      </Stack>
    </Card>
  );
}

function DemoUncollectedModule({ config }: { config: ModuleConfig }) {
  const [source, setSource] = useState<string | null>(null);
  const [prefix, setPrefix] = useState("");
  const [actor, setActor] = useState("");
  const [tag, setTag] = useState("");
  const [studio, setStudio] = useState("");
  const [numberQuery, setNumberQuery] = useState("");
  const [actorQuery, setActorQuery] = useState("");
  const [studioQuery, setStudioQuery] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [actorFilter, setActorFilter] = useState<string | null>(null);
  const [numberFilter, setNumberFilter] = useState("");
  const [studioFilter, setStudioFilter] = useState<string | null>(null);
  const [sourceFilter, setSourceFilter] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [removed, setRemoved] = useState<string[]>([]);

  const isWestern = config.kind === "western";
  const pageSize = 12;
  const scenes = useMemo(() => {
    return config.scenes.filter((scene) => {
      if (removed.includes(scene.id)) return false;
      if (isWestern) {
        if (actorQuery && !scene.actors.includes(actorQuery)) return false;
        if (studioQuery && scene.studio !== studioQuery) return false;
        if (actorFilter && !scene.actors.includes(actorFilter)) return false;
        if (studioFilter && scene.studio !== studioFilter) return false;
        return true;
      }
      if (actorQuery && !scene.actors.some((name) => name.includes(actorQuery))) return false;
      if (numberQuery) {
        const matched =
          config.kind === "japanese-streaming" || /\d$/.test(numberQuery)
            ? scene.number === numberQuery
            : scene.number.startsWith(numberQuery);
        if (!matched) return false;
      }
      if (actorFilter && !scene.actors.includes(actorFilter)) return false;
      if (config.kind === "japanese-streaming" && sourceFilter && scene.source !== sourceFilter)
        return false;
      if ((config.kind === "japanese-censored" || config.kind === "japanese-dvd") && numberFilter) {
        const prefixValue = scene.number.replace(/\d+$/, "").replace(/-$/, "");
        if (prefixValue !== numberFilter) return false;
      }
      return true;
    });
  }, [
    config.kind,
    config.scenes,
    removed,
    isWestern,
    actorQuery,
    studioQuery,
    actorFilter,
    studioFilter,
    sourceFilter,
    numberQuery,
    numberFilter,
  ]);

  const actorOptions = Array.from(new Set(config.scenes.flatMap((scene) => scene.actors))).map(
    (name) => ({
      value: name,
      label: name,
    }),
  );
  const studioOptions = Array.from(
    new Set(config.scenes.map((scene) => scene.studio).filter(Boolean)),
  ).map((name) => ({
    value: name as string,
    label: name as string,
  }));
  const numberPrefixOptions = Array.from(
    new Set(config.scenes.map((scene) => scene.number.replace(/\d+$/, "").replace(/-$/, ""))),
  ).map((value) => ({ value, label: value }));
  const sourceOptions = Array.from(
    new Set(config.scenes.map((scene) => scene.source).filter(Boolean)),
  ).map((value) => ({
    value: value as string,
    label: value as string,
  }));
  const totalPages = Math.max(1, Math.ceil(scenes.length / pageSize));
  const pageItems = scenes.slice((page - 1) * pageSize, page * pageSize);

  function runDemoSearch() {
    if (!source) {
      notifications.show({ color: "yellow", message: "请先选择刮削源" });
      return;
    }
    const hasSearchCondition = isWestern
      ? Boolean(studio.trim() || actor.trim() || tag.trim())
      : Boolean(actor.trim() || tag.trim() || (config.kind === "japanese-dvd" && prefix.trim()));
    if (!hasSearchCondition) {
      const message = isWestern
        ? "制作商、演员、TAG 至少填写一项"
        : config.kind === "japanese-dvd"
          ? "番号前缀、演员、TAG 至少填写一项"
          : "演员、TAG 至少填写一项";
      notifications.show({ color: "yellow", message });
      return;
    }
    notifications.show({
      color: "blue",
      message: "前端原型：检索条件已就绪，当前尚未连接后端数据接口",
    });
  }

  function runListSearch() {
    setPage(1);
  }

  function clearListSearch() {
    setNumberQuery("");
    setActorQuery("");
    setStudioQuery("");
    setPage(1);
  }

  return (
    <Stack gap="md">
      <Title order={2}>建档检索</Title>

      <Card withBorder radius="md" padding="md">
        <Stack gap="sm">
          <Group grow align="end" wrap="wrap">
            <Select
              label="刮削源"
              placeholder="请选择刮削源"
              data={config.sources}
              value={source}
              onChange={setSource}
              searchable={config.sources.length > 4}
              clearable
              nothingFoundMessage="没有可用来源"
            />
            {isWestern ? (
              <>
                <TextInput
                  label="制作商"
                  placeholder="输入制作商名称"
                  value={studio}
                  onChange={(event) => setStudio(event.currentTarget.value)}
                />
                <TextInput
                  label="演员"
                  placeholder="输入演员名称"
                  value={actor}
                  onChange={(event) => setActor(event.currentTarget.value)}
                />
                <TextInput
                  label="TAG"
                  placeholder="输入 TAG"
                  value={tag}
                  onChange={(event) => setTag(event.currentTarget.value)}
                />
              </>
            ) : config.kind === "japanese-streaming" || config.kind === "japanese-censored" ? (
              <>
                <TextInput
                  label="演员"
                  placeholder="输入演员名称"
                  value={actor}
                  onChange={(event) => setActor(event.currentTarget.value)}
                />
                <TextInput
                  label="TAG"
                  placeholder={
                    config.kind === "japanese-censored" ? "逗号表示 OR 空格表示 AND" : "输入 TAG"
                  }
                  value={tag}
                  onChange={(event) => setTag(event.currentTarget.value)}
                  style={config.kind === "japanese-censored" ? { flex: "1 1 260px" } : undefined}
                />
              </>
            ) : (
              <>
                <TextInput
                  label="番号前缀"
                  placeholder="输入番号前缀"
                  value={prefix}
                  onChange={(event) => setPrefix(event.currentTarget.value)}
                />
                <TextInput
                  label="演员"
                  placeholder="输入演员名称"
                  value={actor}
                  onChange={(event) => setActor(event.currentTarget.value)}
                />
                <TextInput
                  label="TAG"
                  placeholder="输入 TAG"
                  value={tag}
                  onChange={(event) => setTag(event.currentTarget.value)}
                />
              </>
            )}
          </Group>
          <Group justify="flex-end">
            <Button variant="default" onClick={runDemoSearch}>
              增量建档
            </Button>
            <Button onClick={runDemoSearch}>完整建档</Button>
          </Group>
        </Stack>
      </Card>

      <Stack gap="sm">
        <Group justify="space-between" align="center">
          <Box>
            <Title order={5}>未收录名单</Title>
            <Text size="xs" c="dimmed">
              当前显示 {pageItems.length} / 全部 {scenes.length} 条 · 原型演示数据
            </Text>
          </Box>
          <Button
            size="sm"
            variant="default"
            leftSection={<IconRefresh size={15} />}
            onClick={() =>
              notifications.show({
                color: "blue",
                message: "前端原型：刷新清理按钮已就位，尚未连接接口",
              })
            }
          >
            刷新名单
          </Button>
        </Group>

        <Group gap="xs" align="end" wrap="wrap">
          <TextInput
            size="sm"
            label="演员"
            placeholder="输入演员完整名称，精确检索"
            value={actorQuery}
            onChange={(event) => setActorQuery(event.currentTarget.value)}
            style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
          />
          {isWestern ? (
            <TextInput
              size="sm"
              label="制作商"
              placeholder="输入制作商完整名称，精确检索"
              value={studioQuery}
              onChange={(event) => setStudioQuery(event.currentTarget.value)}
              style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
            />
          ) : (
            <TextInput
              size="sm"
              label="番号"
              placeholder="输入番号或番号前缀"
              value={numberQuery}
              onChange={(event) => setNumberQuery(event.currentTarget.value)}
              style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
            />
          )}
          <Button size="sm" onClick={runListSearch}>
            搜索
          </Button>
          <Button size="sm" variant="default" onClick={clearListSearch}>
            清空检索
          </Button>
          <ActionIcon
            size="lg"
            variant={filtersOpen ? "light" : "default"}
            color={filtersOpen ? "blue" : "gray"}
            aria-label={filtersOpen ? "收起筛选" : "展开筛选"}
            onClick={() => setFiltersOpen((open) => !open)}
          >
            <IconFilter size={18} />
          </ActionIcon>
        </Group>

        <Collapse expanded={filtersOpen}>
          <Group gap="sm" align="end" wrap="wrap">
            <Select
              label="演员筛选"
              placeholder="选择演员"
              searchable
              clearable
              data={actorOptions}
              value={actorFilter}
              onChange={(value) => {
                setActorFilter(value);
                setPage(1);
              }}
              w={220}
            />
            {isWestern ? (
              <Select
                label="制作商筛选"
                placeholder="选择制作商"
                searchable
                clearable
                data={studioOptions}
                value={studioFilter}
                onChange={(value) => {
                  setStudioFilter(value);
                  setPage(1);
                }}
                w={220}
              />
            ) : config.kind === "japanese-streaming" ? (
              <Select
                label="来源"
                placeholder="选择来源"
                searchable
                clearable
                data={sourceOptions}
                value={sourceFilter}
                onChange={(value) => {
                  setSourceFilter(value);
                  setPage(1);
                }}
                w={220}
              />
            ) : (
              <Select
                label="番号"
                placeholder="选择番号前缀"
                searchable
                clearable
                data={numberPrefixOptions}
                value={numberFilter || null}
                onChange={(value) => {
                  setNumberFilter(value ?? "");
                  setPage(1);
                }}
                w={220}
              />
            )}
          </Group>
        </Collapse>
        {config.kind === "japanese-streaming" && (
          <Text size="xs" c="dimmed">
            来源筛选按作品实际返回的刮削源区分。
          </Text>
        )}

        <Group gap="xs">
          {actorQuery && (
            <Badge
              variant="light"
              rightSection={
                <ActionIcon
                  size="xs"
                  variant="transparent"
                  aria-label="清除演员检索"
                  onClick={() => {
                    setActorQuery("");
                    setPage(1);
                  }}
                >
                  <IconX size={12} />
                </ActionIcon>
              }
            >
              演员检索：{actorQuery}
            </Badge>
          )}
          {numberQuery && (
            <Badge
              variant="light"
              rightSection={
                <ActionIcon
                  size="xs"
                  variant="transparent"
                  aria-label="清除番号检索"
                  onClick={() => {
                    setNumberQuery("");
                    setPage(1);
                  }}
                >
                  <IconX size={12} />
                </ActionIcon>
              }
            >
              番号检索：{numberQuery}
            </Badge>
          )}
          {studioQuery && (
            <Badge
              variant="light"
              rightSection={
                <ActionIcon
                  size="xs"
                  variant="transparent"
                  aria-label="清除制作商检索"
                  onClick={() => {
                    setStudioQuery("");
                    setPage(1);
                  }}
                >
                  <IconX size={12} />
                </ActionIcon>
              }
            >
              制作商检索：{studioQuery}
            </Badge>
          )}
          {actorFilter && (
            <Badge
              variant="light"
              rightSection={
                <ActionIcon
                  size="xs"
                  variant="transparent"
                  aria-label="清除演员筛选"
                  onClick={() => {
                    setActorFilter(null);
                    setPage(1);
                  }}
                >
                  <IconX size={12} />
                </ActionIcon>
              }
            >
              演员筛选：{actorFilter}
            </Badge>
          )}
          {numberFilter && (
            <Badge
              variant="light"
              rightSection={
                <ActionIcon
                  size="xs"
                  variant="transparent"
                  aria-label="清除番号筛选"
                  onClick={() => {
                    setNumberFilter("");
                    setPage(1);
                  }}
                >
                  <IconX size={12} />
                </ActionIcon>
              }
            >
              番号筛选：{numberFilter}
            </Badge>
          )}
          {sourceFilter && (
            <Badge
              variant="light"
              rightSection={
                <ActionIcon
                  size="xs"
                  variant="transparent"
                  aria-label="清除来源筛选"
                  onClick={() => {
                    setSourceFilter(null);
                    setPage(1);
                  }}
                >
                  <IconX size={12} />
                </ActionIcon>
              }
            >
              来源筛选：{sourceFilter}
            </Badge>
          )}
          {studioFilter && (
            <Badge
              variant="light"
              rightSection={
                <ActionIcon
                  size="xs"
                  variant="transparent"
                  aria-label="清除制作商筛选"
                  onClick={() => {
                    setStudioFilter(null);
                    setPage(1);
                  }}
                >
                  <IconX size={12} />
                </ActionIcon>
              }
            >
              制作商筛选：{studioFilter}
            </Badge>
          )}
        </Group>

        {pageItems.length === 0 ? (
          <Text size="sm" c="dimmed" ta="center" py="xl">
            没有符合条件的未收录作品
          </Text>
        ) : (
          <SimpleGrid cols={{ base: 2, xs: 3, sm: 4, md: 5, lg: 6 }} spacing="sm">
            {pageItems.map((scene) => (
              <DemoSceneCard
                key={scene.id}
                scene={scene}
                config={config}
                onDelete={() => setRemoved((current) => [...current, scene.id])}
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

type SceneGender =
  | "female"
  | "intersex"
  | "male"
  | "non_binary"
  | "transgender_female"
  | "transgender_male"
  | "unknown";

type SavedPerformer = {
  name: string;
  gender: SceneGender;
  actor_id: number | null;
};

type SavedScene = {
  id: number;
  theporndb_uuid: string;
  title: string;
  date: string;
  studio: string;
  performers: SavedPerformer[];
  image_url: string | null;
  created_at: string;
};

type SceneList = {
  items: SavedScene[];
  total: number;
  page: number;
  per_page: number;
};

type SceneFacets = {
  performers: string[];
  studios: string[];
};

type WesternFilters = {
  performer: string[];
  studio: string[];
};

type BuildResult = {
  matched: number;
  added: number;
  already_in_list: number;
  already_collected: number;
  unavailable: number;
  build_mode: "incremental" | "full";
};

function showBuildFailure(error: unknown) {
  const reason = error instanceof Error && error.message.trim() ? error.message : "未知原因";
  notifications.show({ color: "red", message: `建档失败：${reason}` });
}

function saveBuildResult(
  module: UncollectedBuildModule,
  mode: "incremental" | "full",
  result: BuildResult,
) {
  useUIStore.getState().setLastUncollectedBuildResult({
    module,
    mode,
    matched: result.matched,
    collected: result.already_collected,
    listed: result.already_in_list,
    unavailable: result.unavailable,
    added: result.added,
    completedAt: new Date().toISOString(),
  });
  notifications.show({
    color: "blue",
    message:
      `建档完成：命中 ${result.matched} 片库 ${result.already_collected} 名单 ${result.already_in_list} ` +
      `未获取 ${result.unavailable} 新增 ${result.added}`,
  });
}

function BuildResultSummary({ result }: { result: UncollectedBuildResult | undefined }) {
  if (!result) return null;
  const moduleLabels: Record<UncollectedBuildModule, string> = {
    western: "欧美",
    dmm: "DMM",
    aventertainments: "AVEntertainments",
    streaming: "无码流媒体",
  };
  return (
    <Group gap={7} align="center" wrap="wrap">
      <Badge size="sm" variant="light">
        {moduleLabels[result.module]}
      </Badge>
      <Badge size="sm" color={result.mode === "full" ? "violet" : "blue"} variant="light">
        {result.mode === "full" ? "完整" : "增量"}
      </Badge>
      <Text size="xs" c="dimmed">
        建档完成
      </Text>
      <Text size="xs">
        命中{" "}
        <Text component="span" fw={700} c="blue">
          {result.matched}
        </Text>{" "}
        片库{" "}
        <Text component="span" fw={700} c="blue">
          {result.collected}
        </Text>{" "}
        名单{" "}
        <Text component="span" fw={700} c="blue">
          {result.listed}
        </Text>{" "}
        未获取{" "}
        <Text component="span" fw={700} c="blue">
          {result.unavailable}
        </Text>{" "}
        新增{" "}
        <Text component="span" fw={700} c="blue">
          {result.added}
        </Text>
      </Text>
    </Group>
  );
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(url, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? response.statusText);
  }
  return (await response.json()) as T;
}

async function deleteUncollectedRecords<T>(
  scope: "page" | "all",
  currentPageKeys: string[],
  endpoint: string,
  getKey: (item: T) => string,
  deleteItem: (key: string) => Promise<unknown>,
): Promise<number> {
  let keys = currentPageKeys;
  if (scope === "all") {
    const first = await requestJson<{ items: T[]; total: number; per_page: number }>(
      endpoint + "?page=1&per_page=30",
    );
    const items = [...first.items];
    const totalPages = Math.ceil(first.total / first.per_page);
    for (let currentPage = 2; currentPage <= totalPages; currentPage += 1) {
      const next = await requestJson<{ items: T[] }>(
        endpoint + "?page=" + currentPage + "&per_page=30",
      );
      items.push(...next.items);
    }
    keys = items.map(getKey);
  }
  for (const key of keys) await deleteItem(key);
  return keys.length;
}

function actorGenderOrder(gender: SceneGender): number {
  if (gender === "female") return 0;
  if (gender === "transgender_female") return 1;
  if (gender === "male") return 2;
  return 3;
}

function WesternSceneCard({
  scene,
  onDelete,
  removeLabel = "从未收录名单移除",
}: {
  scene: SavedScene;
  onDelete: () => void;
  removeLabel?: string;
}) {
  const actors = scene.performers
    .toSorted((a, b) => actorGenderOrder(a.gender) - actorGenderOrder(b.gender))
    .slice(0, 3);

  return (
    <Card withBorder padding={0} radius="md" style={{ position: "relative", overflow: "hidden" }}>
      <Box pos="relative">
        <AspectRatio ratio={1.5}>
          <Image
            src={scene.image_url ? proxyImageUrl(scene.image_url, "theporndb") : undefined}
            alt={scene.title}
            w="100%"
            h="100%"
            fit="cover"
            fallbackSrc=""
            style={{ display: "block" }}
          />
        </AspectRatio>
        <Tooltip label={removeLabel}>
          <ActionIcon
            color="red"
            variant="filled"
            size="sm"
            aria-label="删除未收录记录"
            onClick={onDelete}
            style={{ position: "absolute", right: 8, bottom: 8, zIndex: 1 }}
          >
            <IconTrash size={15} />
          </ActionIcon>
        </Tooltip>
      </Box>

      <Stack gap={4} p="sm" style={{ minWidth: 0 }}>
        <Text fw={600} size="sm" lineClamp={1} title={scene.title}>
          {scene.title || "—"}
        </Text>
        <Text size="xs" c="dimmed">
          日期：{scene.date || "—"}
        </Text>
        <Text size="xs" c="dimmed" lineClamp={1} title={scene.studio}>
          制作商：{scene.studio || "—"}
        </Text>
        <Text
          size="xs"
          c="dimmed"
          title={scene.theporndb_uuid}
          style={{ overflow: "hidden", whiteSpace: "nowrap", textOverflow: "ellipsis" }}
        >
          UUID：{scene.theporndb_uuid}
        </Text>
        <Box
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
            columnGap: 8,
            rowGap: 5,
            paddingRight: 4,
          }}
        >
          {actors.map((actor) => (
            <Box key={actor.actor_id ?? actor.name} style={{ minWidth: 0, width: "100%" }}>
              <FacetBadge
                kind="actor"
                id={actor.actor_id}
                name={actor.name}
                gender={actor.gender}
                size="sm"
                variant="light"
                fullWidth
                style={{
                  display: "flex",
                  width: "100%",
                  maxWidth: "100%",
                  minWidth: 0,
                  overflow: "hidden",
                  whiteSpace: "nowrap",
                  textOverflow: "ellipsis",
                  boxSizing: "border-box",
                }}
              />
            </Box>
          ))}
        </Box>
      </Stack>
    </Card>
  );
}

type DmmPerformer = {
  name: string;
  gender: SceneGender;
  actor_id: number | null;
};

type DmmScene = {
  id: number;
  number: string;
  delivery_date: string;
  performers: DmmPerformer[];
  poster_url: string | null;
  created_at: string;
};

type DmmSceneList = {
  items: DmmScene[];
  total: number;
  page: number;
  per_page: number;
};

type DmmBuildResult = BuildResult;

function DmmSceneCard({ scene, onDelete }: { scene: DmmScene; onDelete: () => void }) {
  const actors = scene.performers
    .toSorted((a, b) => actorGenderOrder(a.gender) - actorGenderOrder(b.gender))
    .slice(0, 2);

  return (
    <Card withBorder padding={0} radius="md" style={{ position: "relative", overflow: "hidden" }}>
      <Box pos="relative">
        <AspectRatio ratio={0.7}>
          {scene.poster_url ? (
            <Image
              src={scene.poster_url}
              alt={scene.number}
              w="100%"
              h="100%"
              fit="cover"
              style={{ display: "block" }}
            />
          ) : (
            <Box
              bg="var(--mantine-color-default-hover)"
              w="100%"
              h="100%"
              style={{
                display: "grid",
                placeItems: "center",
                color: "var(--mantine-color-dimmed)",
              }}
            >
              <Text size="xs">暂无海报</Text>
            </Box>
          )}
        </AspectRatio>
        <Tooltip label="从未收录名单移除">
          <ActionIcon
            color="red"
            variant="filled"
            size="sm"
            aria-label="删除未收录记录"
            onClick={onDelete}
            style={{ position: "absolute", right: 8, bottom: 8, zIndex: 1 }}
          >
            <IconTrash size={15} />
          </ActionIcon>
        </Tooltip>
      </Box>
      <Stack gap={4} p="sm" style={{ minWidth: 0 }}>
        <Text fw={700} size="sm" lineClamp={1} title={scene.number}>
          {scene.number}
        </Text>
        <Text size="xs" c="dimmed">
          配信日期：{scene.delivery_date || "—"}
        </Text>
        <Box
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
            columnGap: 6,
            rowGap: 5,
            minWidth: 0,
          }}
        >
          {actors.map((actor) => (
            <Box key={actor.actor_id ?? actor.name} style={{ minWidth: 0, width: "100%" }}>
              <FacetBadge
                kind="actor"
                id={actor.actor_id}
                name={actor.name}
                gender={actor.gender}
                size="sm"
                variant="light"
                fullWidth
                style={{
                  display: "flex",
                  width: "100%",
                  maxWidth: "100%",
                  minWidth: 0,
                  overflow: "hidden",
                  whiteSpace: "nowrap",
                  textOverflow: "ellipsis",
                  boxSizing: "border-box",
                }}
              />
            </Box>
          ))}
        </Box>
      </Stack>
    </Card>
  );
}

function DmmUncollectedModule({ isActive }: { isActive: boolean }) {
  const cardSize = useUIStore((state) => state.cardSizes.metaGrid);
  const minCardWidth = getPosterGridMinCardWidth(cardSize);
  const queryClient = useQueryClient();
  const [performerInput, setPerformerInput] = useState("");
  const [tagInput, setTagInput] = useState("");
  const [filterPanel, setFilterPanel] = useState({ isActive, open: false });
  if (filterPanel.isActive !== isActive) {
    setFilterPanel({ isActive, open: false });
  }
  const filtersOpen = filterPanel.open;
  const [numberSearchInput, setNumberSearchInput] = useState("");
  const [performerSearchInput, setPerformerSearchInput] = useState("");
  const [searchFilters, setSearchFilters] = useState({ number: "", performer: "" });
  const [performerFilter, setPerformerFilter] = useState<string[]>([]);
  const [numberPrefixFilter, setNumberPrefixFilter] = useState<string[]>([]);
  const [page, setPage] = useState(1);

  const listQuery = useQuery({
    queryKey: ["uncollected-dmm-scenes", page, searchFilters, performerFilter, numberPrefixFilter],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), per_page: "30" });
      if (searchFilters.number) params.set("query", searchFilters.number);
      if (searchFilters.performer) params.set("performer", searchFilters.performer);
      for (const performer of performerFilter) params.append("performer", performer);
      for (const prefix of numberPrefixFilter) params.append("number_prefix", prefix);
      return requestJson<DmmSceneList>("/api/uncollected-dmm-scenes?" + params.toString());
    },
    refetchInterval: 30_000,
    refetchOnWindowFocus: "always",
  });

  const facetsQuery = useQuery({
    queryKey: ["uncollected-dmm-scene-facets"],
    queryFn: () =>
      requestJson<{ performers: string[]; number_prefixes: string[] }>(
        "/api/uncollected-dmm-scenes/facets",
      ),
    refetchInterval: 30_000,
    refetchOnWindowFocus: "always",
  });

  const buildMutation = useMutation({
    mutationFn: (buildMode: "incremental" | "full") =>
      requestJson<DmmBuildResult>("/api/uncollected-dmm-scenes/build", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          performer: performerInput.trim(),
          tag: tagInput.trim(),
          build_mode: buildMode,
        }),
      }),
    onSuccess: (result, buildMode) => {
      saveBuildResult("dmm", buildMode, result);
      setPage(1);
      void queryClient.invalidateQueries({ queryKey: ["uncollected-scene-status"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scene-facets"] });
    },
    onError: (error) => showBuildFailure(error),
  });

  const deleteMutation = useMutation({
    mutationFn: (number: string) =>
      requestJson<{ deleted: boolean }>(
        "/api/uncollected-dmm-scenes/" + encodeURIComponent(number),
        {
          method: "DELETE",
        },
      ),
    onSuccess: () => {
      notifications.show({ message: "已从未收录名单移除", color: "blue" });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scene-facets"] });
    },
    onError: (error) => notifications.show({ message: error.message, color: "red" }),
  });

  const listDeleteMutation = useMutation({
    mutationFn: ({ scope, keys }: { scope: "page" | "all"; keys: string[] }) =>
      deleteUncollectedRecords<DmmScene>(
        scope,
        keys,
        "/api/uncollected-dmm-scenes",
        (item) => item.number,
        (key) =>
          requestJson<{ deleted: boolean }>(
            "/api/uncollected-dmm-scenes/" + encodeURIComponent(key),
            { method: "DELETE" },
          ),
      ),
    onSuccess: (count, variables) => {
      notifications.show({
        message:
          variables.scope === "page"
            ? `已删除当前页 ${count} 条作品`
            : `已清空当前名单，共删除 ${count} 条作品`,
        color: "blue",
      });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scene-facets"] });
    },
    onError: (error) => {
      notifications.show({ message: error.message, color: "red" });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scene-facets"] });
    },
  });

  function deleteCurrentPage() {
    const keys = (list?.items ?? []).map((item) => item.number);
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
      requestJson<{ deleted: number }>("/api/uncollected-dmm-scenes/refresh", { method: "POST" }),
    onSuccess: () => {
      notifications.show({ message: "已刷新名单并清理已收录作品", color: "blue" });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scene-facets"] });
    },
    onError: (error) => notifications.show({ message: error.message, color: "red" }),
  });

  const list = listQuery.data;
  const totalPages = Math.max(1, Math.ceil((list?.total ?? 0) / 30));
  const performerOptions = (facetsQuery.data?.performers ?? []).map((name) => ({
    value: name,
    label: name,
  }));

  function searchExistingScenes() {
    setPerformerFilter([]);
    setNumberPrefixFilter([]);
    setSearchFilters({
      number: numberSearchInput.trim(),
      performer: performerSearchInput.trim(),
    });
    setPage(1);
  }

  function clearExistingSearch() {
    setNumberSearchInput("");
    setPerformerSearchInput("");
    setSearchFilters({ number: "", performer: "" });
    setPerformerFilter([]);
    setNumberPrefixFilter([]);
    setPage(1);
  }

  return (
    <Stack gap="md">
      <Title order={2}>建档检索</Title>
      <Card withBorder radius="md" padding="md">
        <Stack gap="sm">
          <Group grow align="end" wrap="nowrap">
            <TextInput
              label="刮削源"
              value="DMM"
              readOnly
              aria-label="刮削源"
              style={{ flex: "1 1 0", minWidth: 0 }}
            />
            <TextInput
              label="演员"
              placeholder="输入演员名称（可留空）"
              value={performerInput}
              onChange={(event) => setPerformerInput(event.currentTarget.value)}
              style={{ flex: "1 1 0", minWidth: 0 }}
            />
            <TextInput
              label="TAG"
              placeholder="逗号表示 OR 空格表示 AND"
              value={tagInput}
              onChange={(event) => setTagInput(event.currentTarget.value)}
              style={{ flex: "1 1 0", minWidth: 0 }}
            />
          </Group>
          <Group justify="flex-end">
            <Button
              variant="default"
              loading={buildMutation.isPending}
              disabled={!performerInput.trim() && !tagInput.trim()}
              onClick={() => buildMutation.mutate("incremental")}
            >
              增量建档
            </Button>
            <Button
              loading={buildMutation.isPending}
              disabled={!performerInput.trim() && !tagInput.trim()}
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
              label="演员"
              placeholder="输入演员完整名称，精确检索"
              value={performerSearchInput}
              onChange={(event) => setPerformerSearchInput(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") searchExistingScenes();
              }}
              style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
            />
            <TextInput
              size="sm"
              label="番号"
              placeholder="输入番号或番号前缀"
              value={numberSearchInput}
              onChange={(event) => setNumberSearchInput(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") searchExistingScenes();
              }}
              style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
            />
            <Button size="sm" onClick={searchExistingScenes}>
              搜索
            </Button>
            <Button size="sm" variant="default" onClick={clearExistingSearch}>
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
              variant="light"
              leftSection={<IconTrash size={15} />}
              loading={listDeleteMutation.isPending}
              disabled={listDeleteMutation.isPending || (list?.items.length ?? 0) === 0}
              onClick={deleteCurrentPage}
            >
              删除
            </Button>
            <Button
              size="sm"
              color="red"
              variant="light"
              leftSection={<IconTrash size={15} />}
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
              label="演员筛选"
              placeholder="选择演员"
              searchable
              data={performerOptions.map((option) => ({
                ...option,
                disabled: performerFilter.includes(option.value),
              }))}
              value={null}
              onChange={(value) => {
                if (value && !performerFilter.includes(value)) {
                  setPerformerFilter((current) => [...current, value]);
                  setSearchFilters({ number: "", performer: "" });
                  setPage(1);
                }
              }}
              w={220}
            />
            <Select
              label="番号筛选"
              placeholder="选择番号前缀"
              searchable
              data={(facetsQuery.data?.number_prefixes ?? []).map((value) => ({
                value,
                label: value,
                disabled: numberPrefixFilter.includes(value),
              }))}
              value={null}
              onChange={(value) => {
                if (value && !numberPrefixFilter.includes(value)) {
                  setNumberPrefixFilter((current) => [...current, value]);
                  setSearchFilters({ number: "", performer: "" });
                  setPage(1);
                }
              }}
              w={220}
            />
          </Group>
        </Collapse>

        {(performerFilter.length > 0 || numberPrefixFilter.length > 0) && (
          <Group gap="xs" wrap="wrap">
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
            {numberPrefixFilter.map((prefix) => (
              <UncollectedFilterChip
                key={prefix}
                kind="number"
                label={`番号：${prefix}`}
                onRemove={() => {
                  setNumberPrefixFilter((current) => current.filter((value) => value !== prefix));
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
            暂无未收录作品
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
              <DmmSceneCard
                key={scene.id}
                scene={scene}
                onDelete={() => deleteMutation.mutate(scene.number)}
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

type AventertainmentsPerformer = {
  name: string;
  gender: SceneGender;
  actor_id: number | null;
};

type AventertainmentsScene = {
  id: number;
  number: string;
  performers: AventertainmentsPerformer[];
  poster_url: string | null;
  created_at: string;
};

type AventertainmentsSceneList = {
  items: AventertainmentsScene[];
  total: number;
  page: number;
  per_page: number;
};

function AventertainmentsSceneCard({
  scene,
  onDelete,
}: {
  scene: AventertainmentsScene;
  onDelete: () => void;
}) {
  const actors = scene.performers
    .toSorted((a, b) => actorGenderOrder(a.gender) - actorGenderOrder(b.gender))
    .slice(0, 2);

  return (
    <Card withBorder padding={0} radius="md" style={{ position: "relative", overflow: "hidden" }}>
      <Box pos="relative">
        <AspectRatio ratio={0.7}>
          {scene.poster_url ? (
            <Image
              src={scene.poster_url}
              alt={scene.number}
              w="100%"
              h="100%"
              fit="cover"
              style={{ display: "block" }}
            />
          ) : (
            <Box
              bg="var(--mantine-color-default-hover)"
              w="100%"
              h="100%"
              style={{
                display: "grid",
                placeItems: "center",
                color: "var(--mantine-color-dimmed)",
              }}
            >
              <Text size="xs">暂无海报</Text>
            </Box>
          )}
        </AspectRatio>
        <Tooltip label="从未收录名单移除">
          <ActionIcon
            color="red"
            variant="filled"
            size="sm"
            aria-label="删除未收录记录"
            onClick={onDelete}
            style={{ position: "absolute", right: 8, bottom: 8, zIndex: 1 }}
          >
            <IconTrash size={15} />
          </ActionIcon>
        </Tooltip>
      </Box>
      <Stack gap={4} p="sm" style={{ minWidth: 0 }}>
        <Text fw={700} size="sm" lineClamp={1} title={scene.number}>
          {scene.number}
        </Text>
        <Box
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
            columnGap: 6,
            rowGap: 5,
            minWidth: 0,
          }}
        >
          {actors.map((actor) => (
            <Box key={actor.actor_id ?? actor.name} style={{ minWidth: 0, width: "100%" }}>
              <FacetBadge
                kind="actor"
                id={actor.actor_id}
                name={actor.name}
                gender={actor.gender}
                size="sm"
                variant="light"
                fullWidth
                style={{
                  display: "flex",
                  width: "100%",
                  maxWidth: "100%",
                  minWidth: 0,
                  overflow: "hidden",
                  whiteSpace: "nowrap",
                  textOverflow: "ellipsis",
                  boxSizing: "border-box",
                }}
              />
            </Box>
          ))}
        </Box>
      </Stack>
    </Card>
  );
}

function AventertainmentsUncollectedModule({ isActive }: { isActive: boolean }) {
  const cardSize = useUIStore((state) => state.cardSizes.metaGrid);
  const minCardWidth = getPosterGridMinCardWidth(cardSize);
  const queryClient = useQueryClient();
  const [performerInput, setPerformerInput] = useState("");
  const [tagInput, setTagInput] = useState("");
  const [filterPanel, setFilterPanel] = useState({ isActive, open: false });
  if (filterPanel.isActive !== isActive) {
    setFilterPanel({ isActive, open: false });
  }
  const filtersOpen = filterPanel.open;
  const [numberSearchInput, setNumberSearchInput] = useState("");
  const [performerSearchInput, setPerformerSearchInput] = useState("");
  const [searchFilters, setSearchFilters] = useState({ number: "", performer: "" });
  const [performerFilter, setPerformerFilter] = useState<string[]>([]);
  const [numberPrefixFilter, setNumberPrefixFilter] = useState<string[]>([]);
  const [page, setPage] = useState(1);

  const listQuery = useQuery({
    queryKey: [
      "uncollected-aventertainments-scenes",
      page,
      searchFilters,
      performerFilter,
      numberPrefixFilter,
    ],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), per_page: "30" });
      if (searchFilters.number) params.set("query", searchFilters.number);
      if (searchFilters.performer) params.set("performer", searchFilters.performer);
      for (const performer of performerFilter) params.append("performer", performer);
      for (const prefix of numberPrefixFilter) params.append("number_prefix", prefix);
      return requestJson<AventertainmentsSceneList>(
        "/api/uncollected-aventertainments?" + params.toString(),
      );
    },
    refetchInterval: 30_000,
    refetchOnWindowFocus: "always",
  });

  const facetsQuery = useQuery({
    queryKey: ["uncollected-aventertainments-scene-facets"],
    queryFn: () =>
      requestJson<{ performers: string[]; number_prefixes: string[] }>(
        "/api/uncollected-aventertainments/facets",
      ),
    refetchInterval: 30_000,
    refetchOnWindowFocus: "always",
  });

  const buildMutation = useMutation({
    mutationFn: (buildMode: "incremental" | "full") =>
      requestJson<BuildResult>("/api/uncollected-aventertainments/build", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          performer: performerInput.trim(),
          tag: tagInput.trim(),
          build_mode: buildMode,
        }),
      }),
    onSuccess: (result, buildMode) => {
      saveBuildResult("aventertainments", buildMode, result);
      setPage(1);
      void queryClient.invalidateQueries({ queryKey: ["uncollected-scene-status"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-aventertainments-scenes"] });
      void queryClient.invalidateQueries({
        queryKey: ["uncollected-aventertainments-scene-facets"],
      });
    },
    onError: (error) => showBuildFailure(error),
  });

  const deleteMutation = useMutation({
    mutationFn: (number: string) =>
      requestJson<{ deleted: boolean }>(
        "/api/uncollected-aventertainments/" + encodeURIComponent(number),
        { method: "DELETE" },
      ),
    onSuccess: () => {
      notifications.show({ message: "已从未收录名单移除", color: "blue" });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-aventertainments-scenes"] });
      void queryClient.invalidateQueries({
        queryKey: ["uncollected-aventertainments-scene-facets"],
      });
    },
    onError: (error) => notifications.show({ message: error.message, color: "red" }),
  });

  const listDeleteMutation = useMutation({
    mutationFn: ({ scope, keys }: { scope: "page" | "all"; keys: string[] }) =>
      deleteUncollectedRecords<AventertainmentsScene>(
        scope,
        keys,
        "/api/uncollected-aventertainments",
        (item) => item.number,
        (key) =>
          requestJson<{ deleted: boolean }>(
            "/api/uncollected-aventertainments/" + encodeURIComponent(key),
            { method: "DELETE" },
          ),
      ),
    onSuccess: (count, variables) => {
      notifications.show({
        message:
          variables.scope === "page"
            ? `已删除当前页 ${count} 条作品`
            : `已清空当前名单，共删除 ${count} 条作品`,
        color: "blue",
      });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-aventertainments-scenes"] });
      void queryClient.invalidateQueries({
        queryKey: ["uncollected-aventertainments-scene-facets"],
      });
    },
    onError: (error) => {
      notifications.show({ message: error.message, color: "red" });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-aventertainments-scenes"] });
      void queryClient.invalidateQueries({
        queryKey: ["uncollected-aventertainments-scene-facets"],
      });
    },
  });

  function deleteCurrentPage() {
    const keys = (list?.items ?? []).map((item) => item.number);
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
      requestJson<{ deleted: number }>("/api/uncollected-aventertainments/refresh", {
        method: "POST",
      }),
    onSuccess: () => {
      notifications.show({ message: "已刷新名单并清理已收录作品", color: "blue" });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-aventertainments-scenes"] });
      void queryClient.invalidateQueries({
        queryKey: ["uncollected-aventertainments-scene-facets"],
      });
    },
    onError: (error) => notifications.show({ message: error.message, color: "red" }),
  });

  const list = listQuery.data;
  const totalPages = Math.max(1, Math.ceil((list?.total ?? 0) / 30));
  const performerOptions = (facetsQuery.data?.performers ?? []).map((name) => ({
    value: name,
    label: name,
  }));

  function startBuild(buildMode: "incremental" | "full") {
    if (/[,，、;；|\r\n]/.test(tagInput)) {
      notifications.show({ color: "red", message: "无码DVD模式下不支持多TAG建档" });
      return;
    }
    buildMutation.mutate(buildMode);
  }

  function searchExistingScenes() {
    setPerformerFilter([]);
    setNumberPrefixFilter([]);
    setSearchFilters({
      number: numberSearchInput.trim(),
      performer: performerSearchInput.trim(),
    });
    setPage(1);
  }

  function clearExistingSearch() {
    setNumberSearchInput("");
    setPerformerSearchInput("");
    setSearchFilters({ number: "", performer: "" });
    setPerformerFilter([]);
    setNumberPrefixFilter([]);
    setPage(1);
  }

  return (
    <Stack gap="md">
      <Title order={2}>建档检索</Title>
      <Card withBorder radius="md" padding="md">
        <Stack gap="sm">
          <Group grow align="end" wrap="nowrap">
            <TextInput
              label="刮削源"
              value="AVEntertainments"
              readOnly
              aria-label="刮削源"
              style={{ flex: "1 1 0", minWidth: 0 }}
            />
            <TextInput
              label="演员"
              placeholder="输入演员名称"
              value={performerInput}
              disabled={Boolean(tagInput.trim())}
              onChange={(event) => setPerformerInput(event.currentTarget.value)}
              style={{ flex: "1 1 0", minWidth: 0 }}
            />
            <TextInput
              label="TAG"
              placeholder="输入单个已映射的 TAG"
              value={tagInput}
              disabled={Boolean(performerInput.trim())}
              onChange={(event) => setTagInput(event.currentTarget.value)}
              style={{ flex: "1 1 0", minWidth: 0 }}
            />
          </Group>
          <Group justify="flex-end">
            <Button
              variant="default"
              loading={buildMutation.isPending}
              disabled={!performerInput.trim() && !tagInput.trim()}
              onClick={() => startBuild("incremental")}
            >
              增量建档
            </Button>
            <Button
              loading={buildMutation.isPending}
              disabled={!performerInput.trim() && !tagInput.trim()}
              onClick={() => startBuild("full")}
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
              label="演员"
              placeholder="输入演员完整名称，精确检索"
              value={performerSearchInput}
              onChange={(event) => setPerformerSearchInput(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") searchExistingScenes();
              }}
              style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
            />
            <TextInput
              size="sm"
              label="番号"
              placeholder="输入番号或番号前缀"
              value={numberSearchInput}
              onChange={(event) => setNumberSearchInput(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") searchExistingScenes();
              }}
              style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
            />
            <Button size="sm" onClick={searchExistingScenes}>
              搜索
            </Button>
            <Button size="sm" variant="default" onClick={clearExistingSearch}>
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
              variant="light"
              leftSection={<IconTrash size={15} />}
              loading={listDeleteMutation.isPending}
              disabled={listDeleteMutation.isPending || (list?.items.length ?? 0) === 0}
              onClick={deleteCurrentPage}
            >
              删除
            </Button>
            <Button
              size="sm"
              color="red"
              variant="light"
              leftSection={<IconTrash size={15} />}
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
              label="演员筛选"
              placeholder="选择演员"
              searchable
              data={performerOptions.map((option) => ({
                ...option,
                disabled: performerFilter.includes(option.value),
              }))}
              value={null}
              onChange={(value) => {
                if (value && !performerFilter.includes(value)) {
                  setPerformerFilter((current) => [...current, value]);
                  setSearchFilters({ number: "", performer: "" });
                  setPage(1);
                }
              }}
              w={220}
            />
            <Select
              label="番号筛选"
              placeholder="选择番号前缀"
              searchable
              data={(facetsQuery.data?.number_prefixes ?? []).map((value) => ({
                value,
                label: value,
                disabled: numberPrefixFilter.includes(value),
              }))}
              value={null}
              onChange={(value) => {
                if (value && !numberPrefixFilter.includes(value)) {
                  setNumberPrefixFilter((current) => [...current, value]);
                  setSearchFilters({ number: "", performer: "" });
                  setPage(1);
                }
              }}
              w={220}
            />
          </Group>
        </Collapse>

        {(performerFilter.length > 0 || numberPrefixFilter.length > 0) && (
          <Group gap="xs" wrap="wrap">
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
            {numberPrefixFilter.map((prefix) => (
              <UncollectedFilterChip
                key={prefix}
                kind="number"
                label={`番号：${prefix}`}
                onRemove={() => {
                  setNumberPrefixFilter((current) => current.filter((value) => value !== prefix));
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
            暂无未收录作品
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
              <AventertainmentsSceneCard
                key={scene.id}
                scene={scene}
                onDelete={() => deleteMutation.mutate(scene.number)}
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

export function WesternUncollectedModule({
  isActive,
  apiPrefix = "/api/uncollected-scenes",
  queryKeyPrefix = "uncollected-scenes",
  showBuilder = true,
  listTitle = "未收录名单",
  removeLabel = "从未收录名单移除",
}: {
  isActive: boolean;
  apiPrefix?: string;
  queryKeyPrefix?: string;
  showBuilder?: boolean;
  listTitle?: string;
  removeLabel?: string;
}) {
  const coverCardSize = useUIStore((state) => state.cardSizes.metaCover);
  const minCardWidth = getPosterGridMinCardWidth(coverCardSize);
  const queryClient = useQueryClient();
  const [studioInput, setStudioInput] = useState("");
  const [performerInput, setPerformerInput] = useState("");
  const [tagInput, setTagInput] = useState("");
  const [filterPanel, setFilterPanel] = useState({ isActive, open: false });
  if (filterPanel.isActive !== isActive) {
    setFilterPanel({ isActive, open: false });
  }
  const filtersOpen = filterPanel.open;
  const [performerSearchInput, setPerformerSearchInput] = useState("");
  const [studioSearchInput, setStudioSearchInput] = useState("");
  const [searchFilters, setSearchFilters] = useState({ performer: "", studio: "" });
  const [filters, setFilters] = useState<WesternFilters>({ performer: [], studio: [] });
  const [page, setPage] = useState(1);

  const listQuery = useQuery({
    queryKey: [queryKeyPrefix, page, filters, searchFilters],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), per_page: "30" });
      for (const performer of filters.performer) params.append("performer", performer);
      for (const studio of filters.studio) params.append("studio", studio);
      if (searchFilters.performer) params.set("performer_name", searchFilters.performer);
      if (searchFilters.studio) params.set("studio_name", searchFilters.studio);
      return requestJson<SceneList>(apiPrefix + "?" + params.toString());
    },
    refetchInterval: 30_000,
    refetchOnWindowFocus: "always",
  });

  const facetsQuery = useQuery({
    queryKey: [queryKeyPrefix + "-facets"],
    queryFn: () => requestJson<SceneFacets>(apiPrefix + "/facets"),
    refetchInterval: 30_000,
    refetchOnWindowFocus: "always",
  });

  const buildMutation = useMutation({
    mutationFn: (buildMode: "incremental" | "full") =>
      requestJson<BuildResult>("/api/theporndb-scenes/build-uncollected", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          studio: studioInput.trim(),
          performer: performerInput.trim(),
          tag: tagInput.trim(),
          record_actor_name: performerInput.trim(),
          build_mode: buildMode,
        }),
      }),
    onSuccess: (result, buildMode) => {
      saveBuildResult("western", buildMode, result);
      setPage(1);
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-facets"] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-status"] });
    },
    onError: (error) => showBuildFailure(error),
  });

  const deleteMutation = useMutation({
    mutationFn: (uuid: string) =>
      requestJson<{ deleted: boolean }>(apiPrefix + "/" + encodeURIComponent(uuid), {
        method: "DELETE",
      }),
    onSuccess: () => {
      notifications.show({ message: "已从名单移除作品", color: "blue" });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-facets"] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-status"] });
    },
    onError: (error) => notifications.show({ message: error.message, color: "red" }),
  });

  const listDeleteMutation = useMutation({
    mutationFn: ({ scope, keys }: { scope: "page" | "all"; keys: string[] }) =>
      deleteUncollectedRecords<SavedScene>(
        scope,
        keys,
        apiPrefix,
        (item) => item.theporndb_uuid,
        (key) =>
          requestJson<{ deleted: boolean }>(apiPrefix + "/" + encodeURIComponent(key), {
            method: "DELETE",
          }),
      ),
    onSuccess: (count, variables) => {
      notifications.show({
        message:
          variables.scope === "page"
            ? `已删除当前页 ${count} 条作品`
            : `已清空当前名单，共删除 ${count} 条作品`,
        color: "blue",
      });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-facets"] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-status"] });
    },
    onError: (error) => {
      notifications.show({ message: error.message, color: "red" });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-facets"] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-status"] });
    },
  });

  function deleteCurrentPage() {
    const keys = (list?.items ?? []).map((item) => item.theporndb_uuid);
    if (keys.length === 0) return;
    if (window.confirm("是否删除当前页面的全部作品？")) {
      listDeleteMutation.mutate({ scope: "page", keys });
    }
  }

  function clearAllScenes() {
    if (window.confirm("是否清空当前名单中的全部作品？")) {
      listDeleteMutation.mutate({ scope: "all", keys: [] });
    }
  }

  const refreshMutation = useMutation({
    mutationFn: () => requestJson<{ deleted: number }>(apiPrefix + "/refresh", { method: "POST" }),
    onSuccess: () => {
      notifications.show({ message: "已刷新名单并清理已收录作品", color: "blue" });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-facets"] });
      void queryClient.invalidateQueries({ queryKey: [queryKeyPrefix + "-status"] });
    },
    onError: (error) => notifications.show({ message: error.message, color: "red" }),
  });

  const list = listQuery.data;
  const totalPages = Math.max(1, Math.ceil((list?.total ?? 0) / 30));
  const performerOptions = (facetsQuery.data?.performers ?? []).map((name) => ({
    value: name,
    label: name,
  }));
  const studioOptions = (facetsQuery.data?.studios ?? []).map((name) => ({
    value: name,
    label: name,
  }));
  const activeFilters = [
    searchFilters.performer
      ? { key: "performerQuery" as const, label: "演员精确检索：" + searchFilters.performer }
      : null,
    searchFilters.studio
      ? { key: "studioQuery" as const, label: "制作商精确检索：" + searchFilters.studio }
      : null,
  ].filter(
    (
      item,
    ): item is {
      key: "performerQuery" | "studioQuery";
      label: string;
    } => item !== null,
  );

  function searchExistingScenes() {
    setFilters({ performer: [], studio: [] });
    setSearchFilters({
      performer: performerSearchInput.trim(),
      studio: studioSearchInput.trim(),
    });
    setPage(1);
  }

  function updateFilter(key: keyof WesternFilters, value: string | null) {
    if (!value) return;
    setFilters((current) => ({
      ...current,
      [key]: current[key].includes(value) ? current[key] : [...current[key], value],
    }));
    setSearchFilters((current) => ({ ...current, [key]: "" }));
    if (key === "performer") setPerformerSearchInput("");
    if (key === "studio") setStudioSearchInput("");
    setPage(1);
  }

  function removeFilter(key: "performerQuery" | "studioQuery") {
    const field = key === "performerQuery" ? "performer" : "studio";
    setSearchFilters((current) => ({ ...current, [field]: "" }));
    if (field === "performer") setPerformerSearchInput("");
    if (field === "studio") setStudioSearchInput("");
    setPage(1);
  }

  function clearExistingSearch() {
    setPerformerSearchInput("");
    setStudioSearchInput("");
    setSearchFilters({ performer: "", studio: "" });
    setPage(1);
  }

  return (
    <Stack gap="md">
      {showBuilder && (
        <>
          <Title order={2}>建档检索</Title>
          <Card withBorder radius="md" padding="md">
            <Stack gap="sm">
              <Group grow align="end" wrap="nowrap">
                <TextInput
                  label="制作商"
                  placeholder="输入 ThePornDB 制作商名称"
                  value={studioInput}
                  onChange={(event) => setStudioInput(event.currentTarget.value)}
                />
                <TextInput
                  label="演员"
                  placeholder="展示名或别名，完全匹配"
                  value={performerInput}
                  onChange={(event) => setPerformerInput(event.currentTarget.value)}
                />
                <TextInput
                  label="TAG"
                  placeholder="输入 ThePornDB TAG，完全匹配"
                  value={tagInput}
                  onChange={(event) => setTagInput(event.currentTarget.value)}
                />
              </Group>
              <Group justify="flex-end">
                <Button
                  variant="default"
                  loading={buildMutation.isPending}
                  disabled={!studioInput.trim() && !performerInput.trim() && !tagInput.trim()}
                  onClick={() => buildMutation.mutate("incremental")}
                >
                  增量建档
                </Button>
                <Button
                  loading={buildMutation.isPending}
                  disabled={!studioInput.trim() && !performerInput.trim() && !tagInput.trim()}
                  onClick={() => buildMutation.mutate("full")}
                >
                  完整建档
                </Button>
              </Group>
            </Stack>
          </Card>
        </>
      )}

      <Stack gap="sm">
        <Group justify="space-between" align="center">
          <Box>
            <Title order={4}>{listTitle}</Title>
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
              label="演员"
              placeholder="输入演员完整名称，精确检索"
              aria-label="搜索已建档作品演员"
              value={performerSearchInput}
              onChange={(event) => setPerformerSearchInput(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") searchExistingScenes();
              }}
              style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
            />
            <TextInput
              size="sm"
              label="制作商"
              placeholder="输入制作商完整名称，精确检索"
              aria-label="搜索已建档作品制作商"
              value={studioSearchInput}
              onChange={(event) => setStudioSearchInput(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") searchExistingScenes();
              }}
              style={{ flex: "0 1 220px", width: 220, maxWidth: "100%" }}
            />
            <Button
              size="sm"
              onClick={searchExistingScenes}
              disabled={!performerSearchInput.trim() && !studioSearchInput.trim()}
            >
              搜索
            </Button>
            <Button
              size="sm"
              variant="default"
              onClick={clearExistingSearch}
              disabled={
                !searchFilters.performer &&
                !searchFilters.studio &&
                !performerSearchInput &&
                !studioSearchInput
              }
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
              variant="light"
              leftSection={<IconTrash size={15} />}
              loading={listDeleteMutation.isPending}
              disabled={listDeleteMutation.isPending || (list?.items.length ?? 0) === 0}
              onClick={deleteCurrentPage}
            >
              删除
            </Button>
            <Button
              size="sm"
              color="red"
              variant="light"
              leftSection={<IconTrash size={15} />}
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
              label="演员"
              placeholder="选择演员"
              searchable
              nothingFoundMessage="名单中没有匹配演员"
              data={performerOptions.map((option) => ({
                ...option,
                disabled: filters.performer.includes(option.value),
              }))}
              value={null}
              onChange={(value) => updateFilter("performer", value)}
              w={220}
            />
            <Select
              label="制作商"
              placeholder="选择制作商"
              searchable
              nothingFoundMessage="名单中没有匹配制作商"
              data={studioOptions.map((option) => ({
                ...option,
                disabled: filters.studio.includes(option.value),
              }))}
              value={null}
              onChange={(value) => updateFilter("studio", value)}
              w={220}
            />
          </Group>
        </Collapse>

        {(filters.performer.length > 0 ||
          filters.studio.length > 0 ||
          activeFilters.length > 0) && (
          <Group gap="xs" wrap="wrap">
            {filters.performer.map((name) => (
              <UncollectedFilterChip
                key={name}
                kind="actor"
                label={`演员：${name}`}
                onRemove={() => {
                  setFilters((current) => ({
                    ...current,
                    performer: current.performer.filter((value) => value !== name),
                  }));
                  setPage(1);
                }}
              />
            ))}
            {filters.studio.map((name) => (
              <UncollectedFilterChip
                key={name}
                kind="studio"
                label={`制作商：${name}`}
                onRemove={() => {
                  setFilters((current) => ({
                    ...current,
                    studio: current.studio.filter((value) => value !== name),
                  }));
                  setPage(1);
                }}
              />
            ))}
            {activeFilters.map((filter) => (
              <Badge
                key={filter.key}
                variant="light"
                rightSection={
                  <ActionIcon
                    size="xs"
                    variant="transparent"
                    color="gray"
                    aria-label={"移除" + filter.label}
                    onClick={() => removeFilter(filter.key)}
                  >
                    <IconX size={12} />
                  </ActionIcon>
                }
              >
                {filter.label}
              </Badge>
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
            {activeFilters.length > 0 || filters.performer.length > 0 || filters.studio.length > 0
              ? "没有符合筛选条件的作品"
              : "暂无作品"}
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
              <WesternSceneCard
                key={scene.id}
                scene={scene}
                removeLabel={removeLabel}
                onDelete={() => deleteMutation.mutate(scene.theporndb_uuid)}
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

function UncollectedModule({ config, isActive }: { config: ModuleConfig; isActive: boolean }) {
  if (config.kind === "western") return <WesternUncollectedModule isActive={isActive} />;
  if (config.kind === "japanese-censored") return <DmmUncollectedModule isActive={isActive} />;
  if (config.kind === "japanese-dvd") {
    return <AventertainmentsUncollectedModule isActive={isActive} />;
  }
  if (config.kind === "japanese-streaming") {
    return <StreamingUncollectedModule isActive={isActive} />;
  }
  return <DemoUncollectedModule config={config} />;
}

function UncollectedScenesPage() {
  const [activeModule, setActiveModule] = useState<ModuleKind>("japanese-censored");
  const [helpOpened, setHelpOpened] = useState(false);
  const [helpPage, setHelpPage] = useState(0);
  const lastBuildResult = useUIStore((state) => state.lastUncollectedBuildResult);
  const resultModule: UncollectedBuildModule =
    activeModule === "japanese-censored"
      ? "dmm"
      : activeModule === "japanese-dvd"
        ? "aventertainments"
        : activeModule === "japanese-streaming"
          ? "streaming"
          : "western";

  const descriptions: Record<ModuleKind, string> = {
    "japanese-censored": "有码作品",
    "japanese-dvd": "无码DVD作品",
    "japanese-streaming": "无码流媒体作品",
    western: "欧美作品",
  };

  return (
    <Stack gap="md">
      <Box>
        <Group justify="space-between" align="center" gap="sm" wrap="wrap">
          <Group gap="sm" align="center" wrap="wrap">
            <Title order={2}>未收录影片管理</Title>
            <BuildResultSummary result={lastBuildResult[resultModule]} />
          </Group>
          <Button
            variant="default"
            leftSection={<IconInfoCircle size={16} />}
            onClick={() => {
              setHelpPage(0);
              setHelpOpened(true);
            }}
          >
            使用说明
          </Button>
        </Group>
        <Text size="sm" c="dimmed" mt={4}>
          选择作品类别，分别管理对应来源的未收录作品。
        </Text>
      </Box>

      <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="sm">
        {modules.map((config) => {
          const active = activeModule === config.kind;
          return (
            <UnstyledButton
              key={config.kind}
              onClick={() => setActiveModule(config.kind)}
              aria-pressed={active}
              style={{ width: "100%", borderRadius: "var(--mantine-radius-md)" }}
            >
              <Card
                withBorder
                radius="md"
                padding="md"
                h="100%"
                style={{
                  borderColor: active ? "var(--mantine-primary-color-filled)" : undefined,
                  background: active ? "var(--mantine-primary-color-light)" : undefined,
                  boxShadow: active
                    ? "inset 0 0 0 1px var(--mantine-primary-color-filled)"
                    : undefined,
                  transition: "border-color 120ms ease, background-color 120ms ease",
                }}
              >
                <Stack gap={5}>
                  <Group justify="space-between" align="center" wrap="nowrap">
                    <Text fw={700} size="sm">
                      {config.title}
                    </Text>
                    {active && (
                      <Badge color="blue" variant="filled">
                        当前模块
                      </Badge>
                    )}
                  </Group>
                  <Text size="xs" c="dimmed">
                    {descriptions[config.kind]}
                  </Text>
                </Stack>
              </Card>
            </UnstyledButton>
          );
        })}
      </SimpleGrid>

      {modules.map((config) => (
        <Box
          key={config.kind}
          style={{ display: activeModule === config.kind ? undefined : "none" }}
        >
          <UncollectedModule config={config} isActive={activeModule === config.kind} />
        </Box>
      ))}

      <Modal
        opened={helpOpened}
        onClose={() => setHelpOpened(false)}
        title="未收录影片管理说明"
        size="lg"
        centered
      >
        {helpPage === 0 ? (
          <Stack gap="md">
            <Title order={4}>第一页：管理规则</Title>
            <Stack gap={4}>
              <Text fw={700}>一、功能用途</Text>
              <Text size="sm">
                本页面用于暂存尚未进入本地正式片库的影片，方便后续建档和管理。未收录记录与正式片库相互独立，不会直接写入正式影片资料。
              </Text>
            </Stack>
            <Divider />
            <Stack gap={4}>
              <Text fw={700}>二、分类与数据隔离</Text>
              <Text size="sm">
                页面分为日本有码、无码
                DVD、无码流媒体和欧美四个类别。各类别的未收录记录独立管理，搜索、筛选、统计和分页互不混用。
              </Text>
            </Stack>
            <Divider />
            <Stack gap={4}>
              <Text fw={700}>三、作品识别与去重</Text>
              <Text size="sm">
                欧美作品使用 ThePornDB UUID 识别；日本有码、无码 DVD
                和无码流媒体作品使用各自规则处理后的番号识别。不同来源按各自规则匹配，不跨来源混合识别。
              </Text>
            </Stack>
            <Divider />
            <Stack gap={4}>
              <Text fw={700}>四、刷新并清理已收录</Text>
              <Text size="sm">
                点击「刷新并清理已收录」，系统会检查当前类别的未收录记录是否已经存在于本地正式片库，并移除已经收录的对应记录，避免同一作品同时出现在正式片库和未收录列表中。
              </Text>
            </Stack>
            <Divider />
            <Stack gap={4}>
              <Text fw={700}>五、手动删除</Text>
              <Text size="sm">
                可以手动删除不需要保留的未收录记录。删除操作只影响未收录数据，同时会删除该记录对应的本地封面文件，不会影响正式片库中的影片。
              </Text>
            </Stack>
          </Stack>
        ) : (
          <Stack gap="md">
            <Title order={4}>第二页：刮削源数据获取与配置</Title>
            <Stack gap={4}>
              <Text fw={700}>一、检索方式</Text>
              <Text size="sm">仅 DMM 和 ThePornDB 支持组合检索；其他刮削源均只支持单项检索。</Text>
            </Stack>
            <Divider />
            <Stack gap={4}>
              <Text fw={700}>二、演员映射</Text>
              <Text size="sm">
                <b>10musume、1pondo、Pacopacomama</b>{" "}
                共用一张演员映射表。正式影片刮削时可以增量补充有效演员
                ID，也支持在映射管理界面手动添加。
              </Text>
              <Text size="sm">
                <b>DMM</b> 使用独立演员映射表，存放在 DMM
                映射管理界面；同样支持正式影片刮削增量维护和手动添加。
              </Text>
              <Text size="sm">
                手动获取演员 ID：在对应官网找到并点击演员，进入演员页面后，从浏览器地址栏中获取数字
                ID。
              </Text>
              <Text size="sm">
                <b>ThePornDB、Caribbeancom、AVEntertainments</b> 使用官网演员展示名检索，不需要演员
                ID 映射。
              </Text>
            </Stack>
            <Divider />
            <Stack gap={4}>
              <Text fw={700}>三、TAG 映射</Text>
              <Text size="sm">
                <b>DMM、AVEntertainments、HEYZO</b> 各自使用独立 TAG 映射表；
                <b>10musume、1pondo、Pacopacomama</b> 共用一张 TAG 映射表。
              </Text>
              <Text size="sm">
                需要映射的来源：在官网找到并点击对应 TAG，从浏览器地址栏中获取数字 ID，再在对应 TAG
                映射表中建立映射。
              </Text>
              <Text size="sm">
                <b>Caribbeancom</b> 不需要 TAG 映射表，点击官网 TAG
                后，从浏览器地址栏获取对应英文单词，直接作为检索值使用。
              </Text>
              <Text size="sm">
                <b>ThePornDB</b> 不需要 TAG 映射表，直接使用来源提供的英文 TAG。
              </Text>
            </Stack>
            <Divider />
            <Stack gap={4}>
              <Text fw={700}>四、DMM 组合检索规则</Text>
              <Text size="sm">演员与 TAG 条件之间默认使用 AND，必须同时满足。</Text>
              <Text size="sm">只有 DMM 支持输入多个 TAG：</Text>
              <Text size="sm">
                <Code>,</Code>（逗号）表示 OR，满足其中任意一个 TAG 即可，例如{" "}
                <Code>制服,护士</Code>。
              </Text>
              <Text size="sm">
                空格表示 AND，必须同时满足多个 TAG，例如 <Code>制服 护士</Code>。
              </Text>
            </Stack>
            <Divider />
            <Stack gap={4}>
              <Text fw={700}>五、映射输入规则</Text>
              <Text size="sm">
                <b>左侧：检索值。</b>由用户自行决定，可以按照个人习惯填写，不需要与官网演员名称或
                TAG 文本完全一致。
              </Text>
              <Text size="sm">
                <b>右侧：映射 ID。</b>必须与官网获取的数字 ID
                完全一致，只允许填写数字，不得包含其他字符，按照官网实际提供的 ID 原样填写。
              </Text>
            </Stack>
          </Stack>
        )}
        <Group justify="space-between" mt="lg">
          <Button
            variant="default"
            leftSection={<IconChevronLeft size={16} />}
            disabled={helpPage === 0}
            onClick={() => setHelpPage(0)}
          >
            上一页
          </Button>
          <Text size="xs" c="dimmed">
            {helpPage + 1} / 2
          </Text>
          <Button
            rightSection={<IconChevronRight size={16} />}
            disabled={helpPage === 1}
            onClick={() => setHelpPage(1)}
          >
            下一页
          </Button>
        </Group>
      </Modal>
    </Stack>
  );
}

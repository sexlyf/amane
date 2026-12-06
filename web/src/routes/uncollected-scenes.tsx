import {
  ActionIcon,
  AspectRatio,
  Badge,
  Box,
  Button,
  Card,
  Collapse,
  Group,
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
import { IconFilter, IconGenderFemale, IconGenderMale, IconGenderTransgender, IconRefresh, IconTrash, IconX } from "@tabler/icons-react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { type CSSProperties, useMemo, useState } from "react";
import { notifications } from "@mantine/notifications";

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
    sources: ["10musume", "1pondo", "Caribbeancom", "Pacopacomama", "Heyzo", "Tokyo-Hot"],
    poster: "landscape",
    scenes: [
      { id: "s1", number: "一本道-062426_001", source: "1pondo", actors: ["美咲かんな"] },
      { id: "s2", number: "加勒比-062526_002", source: "Caribbeancom", actors: ["小宵こなん", "美咲かんな"] },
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
      { id: "w1", number: "TPDB-8f2a", title: "A New Chapter", studio: "Example Studio", date: "2026-11-18", actors: ["Alexis Crystal", "Mia Malkova"] },
      { id: "w2", number: "TPDB-91bc", title: "Private Session", studio: "Another Studio", date: "2026-10-02", actors: ["Emily Willis"] },
      { id: "w3", number: "TPDB-32de", title: "Late Arrival", studio: "Example Studio", date: "2026-09-14", actors: ["Mia Malkova"] },
      { id: "w4", number: "TPDB-77af", title: "After Hours", studio: "Studio North", date: "2026-08-21", actors: ["Alexis Crystal"] },
    ],
  },
];

function CoverPlaceholder({ kind, landscape }: { kind: ModuleKind; landscape: boolean }) {
  const label = kind === "japanese-censored"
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
        background: "linear-gradient(145deg, var(--mantine-color-dark-6), var(--mantine-color-dark-4))",
        display: "grid",
        placeItems: "center",
        color: "var(--mantine-color-gray-4)",
        borderRadius: "var(--mantine-radius-sm)",
        border: "1px solid var(--mantine-color-default-border)",
      }}
    >
      <Stack align="center" gap={4}>
        <Text size="xs" fw={700} c="gray.3">{landscape ? "COVER" : "POSTER"}</Text>
        <Text size="xs" c="gray.5">{label}</Text>
      </Stack>
    </Box>
  );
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
            <Text fw={600} size="sm" lineClamp={1} title={scene.title}>{scene.title}</Text>
            <Text size="xs" c="dimmed" lineClamp={1} title={scene.studio}>制作商：{scene.studio}</Text>
            <Text size="xs" c="dimmed">日期：{scene.date}</Text>
            <Text size="xs" c="dimmed" lineClamp={1} title={scene.number}>UUID：{scene.number}</Text>
          </>
        ) : (
          <>
            <Text fw={700} size="sm" lineClamp={1} title={scene.number}>{scene.number}</Text>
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
            gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
            gap: 4,
            minWidth: 0,
          }}
        >
          {scene.actors.map((name) => {
            const gender = scene.actorGenders?.[name] ?? "female";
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
                  <Link to="/actors/$actorId" params={{ actorId: String(actorId) }} style={chipStyle}>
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
          <Text size="xs" c="dimmed">—</Text>
        )}
      </Stack>
    </Card>
  );
}

function UncollectedModule({ config }: { config: ModuleConfig }) {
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
        const matched = config.kind === "japanese-streaming" || /\d$/.test(numberQuery)
          ? scene.number === numberQuery
          : scene.number.startsWith(numberQuery);
        if (!matched) return false;
      }
      if (actorFilter && !scene.actors.includes(actorFilter)) return false;
      if (config.kind === "japanese-streaming" && sourceFilter && scene.source !== sourceFilter) return false;
      if ((config.kind === "japanese-censored" || config.kind === "japanese-dvd") && numberFilter) {
        const prefixValue = scene.number.replace(/\d+$/, "").replace(/-$/, "");
        if (prefixValue !== numberFilter) return false;
      }
      return true;
    });
  }, [config.kind, config.scenes, removed, isWestern, actorQuery, studioQuery, actorFilter, studioFilter, sourceFilter, numberQuery, numberFilter]);

  const actorOptions = Array.from(new Set(config.scenes.flatMap((scene) => scene.actors))).map((name) => ({
    value: name,
    label: name,
  }));
  const studioOptions = Array.from(new Set(config.scenes.map((scene) => scene.studio).filter(Boolean))).map((name) => ({
    value: name as string,
    label: name as string,
  }));
  const numberPrefixOptions = Array.from(new Set(config.scenes.map((scene) => scene.number.replace(/\d+$/, "").replace(/-$/, "")))).map((value) => ({ value, label: value }));
  const sourceOptions = Array.from(new Set(config.scenes.map((scene) => scene.source).filter(Boolean))).map((value) => ({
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
      : config.kind === "japanese-streaming"
        ? Boolean(actor.trim() || tag.trim())
        : Boolean(prefix.trim() || actor.trim() || tag.trim());
    if (!hasSearchCondition) {
      const message = isWestern
        ? "制作商、演员、TAG 至少填写一项"
        : config.kind === "japanese-streaming"
          ? "演员、TAG 至少填写一项"
          : "番号前缀、演员、TAG 至少填写一项";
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
            <Group justify="flex-end">
              <Text size="xs" c="dimmed">先选择来源，再填写检索条件</Text>
            </Group>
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
              ) : config.kind === "japanese-streaming" ? (
                <>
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
              <Button variant="default" onClick={runDemoSearch}>增量建档</Button>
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
              onClick={() => notifications.show({ color: "blue", message: "前端原型：刷新清理按钮已就位，尚未连接接口" })}
            >
              刷新并清理已收录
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
            <Button size="sm" onClick={runListSearch}>搜索</Button>
            <Button size="sm" variant="default" onClick={clearListSearch}>清空检索</Button>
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
                onChange={(value) => { setActorFilter(value); setPage(1); }}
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
                  onChange={(value) => { setStudioFilter(value); setPage(1); }}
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
                  onChange={(value) => { setSourceFilter(value); setPage(1); }}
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
                  onChange={(value) => { setNumberFilter(value ?? ""); setPage(1); }}
                  w={220}
                />
              )}
            </Group>
          </Collapse>
          {config.kind === "japanese-streaming" && (
            <Text size="xs" c="dimmed">来源筛选按作品实际返回的刮削源区分。</Text>
          )}

          <Group gap="xs">
            {actorQuery && <Badge variant="light" rightSection={<ActionIcon size="xs" variant="transparent" aria-label="清除演员检索" onClick={() => { setActorQuery(""); setPage(1); }}><IconX size={12} /></ActionIcon>}>演员检索：{actorQuery}</Badge>}
            {numberQuery && <Badge variant="light" rightSection={<ActionIcon size="xs" variant="transparent" aria-label="清除番号检索" onClick={() => { setNumberQuery(""); setPage(1); }}><IconX size={12} /></ActionIcon>}>番号检索：{numberQuery}</Badge>}
            {studioQuery && <Badge variant="light" rightSection={<ActionIcon size="xs" variant="transparent" aria-label="清除制作商检索" onClick={() => { setStudioQuery(""); setPage(1); }}><IconX size={12} /></ActionIcon>}>制作商检索：{studioQuery}</Badge>}
            {actorFilter && <Badge variant="light" rightSection={<ActionIcon size="xs" variant="transparent" aria-label="清除演员筛选" onClick={() => { setActorFilter(null); setPage(1); }}><IconX size={12} /></ActionIcon>}>演员筛选：{actorFilter}</Badge>}
            {numberFilter && <Badge variant="light" rightSection={<ActionIcon size="xs" variant="transparent" aria-label="清除番号筛选" onClick={() => { setNumberFilter(""); setPage(1); }}><IconX size={12} /></ActionIcon>}>番号筛选：{numberFilter}</Badge>}
            {sourceFilter && <Badge variant="light" rightSection={<ActionIcon size="xs" variant="transparent" aria-label="清除来源筛选" onClick={() => { setSourceFilter(null); setPage(1); }}><IconX size={12} /></ActionIcon>}>来源筛选：{sourceFilter}</Badge>}
            {studioFilter && <Badge variant="light" rightSection={<ActionIcon size="xs" variant="transparent" aria-label="清除制作商筛选" onClick={() => { setStudioFilter(null); setPage(1); }}><IconX size={12} /></ActionIcon>}>制作商筛选：{studioFilter}</Badge>}
          </Group>

          {pageItems.length === 0 ? (
            <Text size="sm" c="dimmed" ta="center" py="xl">没有符合条件的未收录作品</Text>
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

function UncollectedScenesPage() {
  const [activeModule, setActiveModule] = useState<ModuleKind>("japanese-censored");

  const descriptions: Record<ModuleKind, string> = {
    "japanese-censored": "有码作品",
    "japanese-dvd": "无码DVD作品",
    "japanese-streaming": "无码流媒体作品",
    western: "欧美作品",
  };

  return (
    <Stack gap="md">
      <Box>
        <Title order={2}>未收录影片管理</Title>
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
                  boxShadow: active ? "inset 0 0 0 1px var(--mantine-primary-color-filled)" : undefined,
                  transition: "border-color 120ms ease, background-color 120ms ease",
                }}
              >
                <Stack gap={5}>
                  <Group justify="space-between" align="center" wrap="nowrap">
                    <Text fw={700} size="sm">{config.title}</Text>
                    {active && <Badge color="blue" variant="filled">当前模块</Badge>}
                  </Group>
                  <Text size="xs" c="dimmed">{descriptions[config.kind]}</Text>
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
          <UncollectedModule config={config} />
        </Box>
      ))}
    </Stack>
  );
}

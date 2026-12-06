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
import { IconFilter, IconRefresh, IconTrash, IconX } from "@tabler/icons-react";
import { createFileRoute } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import { notifications } from "@mantine/notifications";

export const Route = createFileRoute("/uncollected-scenes")({
  component: UncollectedScenesPage,
});

type ModuleKind = "japanese-censored" | "japanese-dvd" | "japanese-streaming" | "western";

type DemoScene = {
  id: string;
  number: string;
  actors: string[];
  studio?: string;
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
    title: "日本有码",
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
    title: "日本无码 DVD",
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
    title: "日本无码流媒体",
    sources: ["10musume", "1pondo", "Caribbeancom", "Pacopacomama", "Heyzo", "Tokyo-Hot"],
    poster: "landscape",
    scenes: [
      { id: "s1", number: "一本道-062426_001", actors: ["美咲かんな"] },
      { id: "s2", number: "加勒比-062526_002", actors: ["小宵こなん", "美咲かんな"] },
      { id: "s3", number: "HEYZO-4128", actors: ["小宵こなん"] },
      { id: "s4", number: "10MUSUME-240626_01", actors: ["七ツ森りり"] },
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
            <Text fw={600} size="sm" lineClamp={1}>{scene.title}</Text>
            <Text size="xs" c="dimmed">制作商：{scene.studio}</Text>
            <Text size="xs" c="dimmed">日期：{scene.date}</Text>
            <Text size="xs" c="dimmed" lineClamp={1}>UUID：{scene.number}</Text>
            <Text size="xs" c="dimmed" lineClamp={1}>演员：{scene.actors.join("、")}</Text>
          </>
        ) : (
          <>
            <Text fw={700} size="sm" lineClamp={1} title={scene.number}>{scene.number}</Text>
            <Text size="xs" c="dimmed" lineClamp={2} title={scene.actors.join("、")}>
              演员：{scene.actors.join("、") || "—"}
            </Text>
          </>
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
  const [numberMode, setNumberMode] = useState<"prefix" | "exact">("prefix");
  const [actorQuery, setActorQuery] = useState("");
  const [studioQuery, setStudioQuery] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [actorFilter, setActorFilter] = useState<string | null>(null);
  const [numberFilter, setNumberFilter] = useState("");
  const [numberFilterMode, setNumberFilterMode] = useState<"prefix" | "exact">("prefix");
  const [studioFilter, setStudioFilter] = useState<string | null>(null);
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
        const matched = numberMode === "exact"
          ? scene.number === numberQuery
          : scene.number.startsWith(numberQuery);
        if (!matched) return false;
      }
      if (actorFilter && !scene.actors.includes(actorFilter)) return false;
      if (numberFilter && !(numberFilterMode === "exact" ? scene.number === numberFilter : scene.number.startsWith(numberFilter))) return false;
      return true;
    });
  }, [config.scenes, removed, isWestern, actorQuery, studioQuery, actorFilter, studioFilter, numberQuery, numberMode, numberFilter, numberFilterMode]);

  const actorOptions = Array.from(new Set(config.scenes.flatMap((scene) => scene.actors))).map((name) => ({
    value: name,
    label: name,
  }));
  const studioOptions = Array.from(new Set(config.scenes.map((scene) => scene.studio).filter(Boolean))).map((name) => ({
    value: name as string,
    label: name as string,
  }));
  const totalPages = Math.max(1, Math.ceil(scenes.length / pageSize));
  const pageItems = scenes.slice((page - 1) * pageSize, page * pageSize);

  function runDemoSearch() {
    if (!source) {
      notifications.show({ color: "yellow", message: "请先选择刮削源" });
      return;
    }
    if (isWestern ? !studio.trim() : !prefix.trim() && !actor.trim() && !tag.trim()) {
      notifications.show({ color: "yellow", message: isWestern ? "请输入制作商" : "番号前缀、演员、TAG 至少填写一项" });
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
    <Card withBorder radius="lg" padding="md">
      <Stack gap="md">
        <Group justify="space-between" align="center">
          <Title order={3}>{config.title}</Title>
          <Badge variant="light" color="gray">独立模块</Badge>
        </Group>

        <Card withBorder radius="md" padding="md" bg="var(--mantine-color-body)">
          <Stack gap="sm">
            <Group justify="space-between">
              <Title order={5}>建档检索</Title>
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
                <TextInput
                  label="制作商"
                  placeholder="输入制作商名称"
                  value={studio}
                  onChange={(event) => setStudio(event.currentTarget.value)}
                />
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
              style={{ flex: "1 1 200px" }}
            />
            {isWestern ? (
              <TextInput
                size="sm"
                label="制作商"
                placeholder="输入制作商完整名称，精确检索"
                value={studioQuery}
                onChange={(event) => setStudioQuery(event.currentTarget.value)}
                style={{ flex: "1 1 200px" }}
              />
            ) : (
              <Stack gap={4} style={{ flex: "1 1 260px" }}>
                <Text size="xs" fw={500}>番号检索</Text>
                <Group gap={0} wrap="nowrap">
                  <Select
                    size="sm"
                    data={[{ value: "prefix", label: "前缀" }, { value: "exact", label: "精确" }]}
                    value={numberMode}
                    onChange={(value) => setNumberMode(value === "exact" ? "exact" : "prefix")}
                    w={94}
                    allowDeselect={false}
                  />
                  <TextInput
                    size="sm"
                    placeholder={numberMode === "prefix" ? "输入番号前缀" : "输入完整番号"}
                    value={numberQuery}
                    onChange={(event) => setNumberQuery(event.currentTarget.value)}
                    style={{ flex: 1 }}
                  />
                </Group>
              </Stack>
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
              ) : (
                <Stack gap={4}>
                  <Text size="xs" fw={500}>番号筛选</Text>
                  <Group gap={0} wrap="nowrap">
                    <Select
                      data={[{ value: "prefix", label: "前缀" }, { value: "exact", label: "精确" }]}
                      value={numberFilterMode}
                      onChange={(value) => { setNumberFilterMode(value === "exact" ? "exact" : "prefix"); setPage(1); }}
                      w={94}
                      allowDeselect={false}
                    />
                    <TextInput
                      placeholder={numberFilterMode === "prefix" ? "输入番号前缀" : "输入完整番号"}
                      value={numberFilter}
                      onChange={(event) => { setNumberFilter(event.currentTarget.value); setPage(1); }}
                      w={190}
                    />
                  </Group>
                </Stack>
              )}
            </Group>
          </Collapse>

          <Group gap="xs">
            {actorQuery && <Badge variant="light" rightSection={<ActionIcon size="xs" variant="transparent" onClick={() => setActorQuery("")}><IconX size={12} /></ActionIcon>}>演员检索：{actorQuery}</Badge>}
            {numberQuery && <Badge variant="light">番号{numberMode === "exact" ? "精确" : "前缀"}：{numberQuery}</Badge>}
            {studioQuery && <Badge variant="light">制作商检索：{studioQuery}</Badge>}
            {actorFilter && <Badge variant="light">演员筛选：{actorFilter}</Badge>}
            {numberFilter && <Badge variant="light">番号{numberFilterMode === "exact" ? "精确" : "前缀"}筛选：{numberFilter}</Badge>}
            {studioFilter && <Badge variant="light">制作商筛选：{studioFilter}</Badge>}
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
    </Card>
  );
}

function UncollectedScenesPage() {
  const [activeModule, setActiveModule] = useState<ModuleKind>("japanese-censored");

  const descriptions: Record<ModuleKind, string> = {
    "japanese-censored": "日本有码作品",
    "japanese-dvd": "日本无码 DVD 作品",
    "japanese-streaming": "日本无码流媒体作品",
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

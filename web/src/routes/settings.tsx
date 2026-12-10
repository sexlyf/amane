import {
  Alert,
  Anchor,
  Box,
  Button,
  Center,
  Checkbox,
  Collapse,
  Group,
  Loader,
  NavLink,
  Paper,
  Popover,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Tabs,
  Text,
  TextInput,
  Title,
  UnstyledButton,
} from "@mantine/core";
import {
  IconAlertCircle,
  IconChevronDown,
  IconChevronUp,
  IconPlugConnected,
  IconRefresh,
} from "@tabler/icons-react";
import { createFileRoute } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { z } from "zod";
import {
  isHidden,
  resolveSchema,
  type JSONSchemaObject,
  type SchemaFormInstance,
} from "@/components/schema-form/schema";
import { SchemaForm } from "@/components/schema-form/schema-form";
import { NumberMappingRules } from "@/components/settings/number-mapping-rules";
import { useConfig, useConfigSchema, useUpdateConfig } from "@/hooks/use-config";
import { useNarrowViewport } from "@/hooks/use-narrow-viewport";
import { extractErrorMessage } from "@/lib/api-error";
import { apiFetch } from "@/lib/api-token";
import { notifications } from "@mantine/notifications";

const settingsSearchSchema = z.object({
  section: z.string().optional(),
});
const NUMBER_MAPPING_SECTION = "number_mapping_management";
const EMPTY_NUMBER_MAPPING_RULES: string[] = [];

const DEFAULT_UNCENSORED_STREAMING_NUMBER_RULES = [
  "[0-9]{6}[-_][0-9]{2,3}",
  "N[0-9]+",
  "HEYZO-[0-9]{4}",
];

// Keep these values aligned with ScrapingConfig defaults in src/amane/config/manager.py.
const DEFAULT_CONTENT_ROUTES = {
  censored: ["dmm", "mgstage", "avsox", "avbase", "javbus"],
  uncensored_dvd: ["aventertainments", "caribbeancom_index", "avsox"],
  uncensored_streaming: [
    "10musume",
    "1pondo",
    "caribbeancom",
    "pacopacomama",
    "tokyo_hot",
    "caribbeancompr",
    "d2pass",
    "avsox",
  ],
  chinese: [],
  western: ["theporndb"],
  fc2: ["fc2"],
  amateur: ["mgstage", "dmm"],
  hentai: ["dmm", "hanime1"],
};

const NFO_CATEGORIES = [
  ["basic_info", "基础信息"],
  ["plot_release", "剧情与发行信息"],
  ["people", "人员与制作信息"],
  ["categories", "分类与系列"],
  ["images", "图片与视频"],
  ["ratings", "评分"],
] as const;

function RestoreDefaultButton({
  field,
  defaultValue,
  setValue,
}: {
  field: string;
  defaultValue: unknown;
  setValue: (value: unknown) => void;
}) {
  const { t } = useTranslation("settings");

  return (
    <Button
      key={field}
      size="xs"
      variant="subtle"
      leftSection={<IconRefresh size={14} />}
      onClick={() => setValue(defaultValue)}
    >
      {t("restoreDefault")}
    </Button>
  );
}

function scrapingFieldActions(field: string, setValue: (value: unknown) => void) {
  const defaults: Record<string, unknown> = {
    poster_ratio: 0.7,
    uncensored_poster_ratio: 0.87,
    poster_crop_skip_ratio: 0.9,
    content_routes: DEFAULT_CONTENT_ROUTES,
    uncensored_streaming_number_rules: DEFAULT_UNCENSORED_STREAMING_NUMBER_RULES,
    number_mapping_rules: [],
    uncollected_number_mapping_rules: [],
    mosaic_rules: { cracked: "破解,克破,CRACKED,-U,-UC", leaked: "流出,LEAKED" },
    litepan_strm_path_template: "/api/strm/play/{account_id}/{file_id}",
  };

  if (!(field in defaults)) return null;

  return <RestoreDefaultButton field={field} defaultValue={defaults[field]} setValue={setValue} />;
}

interface NfoOutputSettingsProps {
  schema: JSONSchemaObject;
  values: Record<string, unknown>;
  saving: boolean;
  onSave: (categoryKey: string, fullCategory: Record<string, unknown>) => void;
}

function NfoOutputSettings({ schema, values, saving, onSave }: NfoOutputSettingsProps) {
  const { t } = useTranslation("settings");

  const [activeCategory, setActiveCategory] = useState<string>("basic_info");

  const categories = NFO_CATEGORIES.filter(([key]) => {
    const categorySchema = schema.properties?.[key];
    return categorySchema !== undefined && typeof categorySchema !== "boolean";
  });

  const activeDefinition = categories.find(([key]) => key === activeCategory);
  const activeKey = activeDefinition?.[0] ?? categories[0]?.[0];

  if (!activeKey) return null;

  const categorySchema = schema.properties?.[activeKey];
  if (!categorySchema || typeof categorySchema === "boolean") return null;

  const categoryValues = (values[activeKey] as Record<string, unknown> | undefined) ?? {};

  const categoryTitle = String(
    t(`fields.nfo_output.${activeKey}.label` as never, {
      defaultValue: activeDefinition?.[1] ?? activeKey,
    }),
  );

  return (
    <Stack gap="md">
      <Tabs
        value={activeKey}
        onChange={(value) => {
          if (value) setActiveCategory(value);
        }}
        variant="pills"
        keepMounted={false}
      >
        <Tabs.List style={{ flexWrap: "wrap" }}>
          {categories.map(([key, fallbackLabel]) => {
            const label = String(
              t(`fields.nfo_output.${key}.label` as never, {
                defaultValue: fallbackLabel,
              }),
            );

            return (
              <Tabs.Tab key={key} value={key}>
                {label}
              </Tabs.Tab>
            );
          })}
        </Tabs.List>
      </Tabs>

      <Text fw={600}>{categoryTitle}</Text>

      {activeKey === "categories" ? (
        <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
          {(["genre", "series"] as const).map((columnKey) => {
            const propertySchema = categorySchema.properties?.[columnKey];
            if (!propertySchema) return null;
            const isSeries = columnKey === "series";
            const columnSchema: JSONSchemaObject = isSeries
              ? { type: "object", properties: { series: propertySchema } }
              : propertySchema;
            const columnValues = isSeries
              ? { series: categoryValues.series }
              : ((categoryValues.genre as Record<string, unknown> | undefined) ?? {});
            const columnTitle = isSeries
              ? String(
                  t("fields.nfo_output.categories.series.label" as never, {
                    defaultValue: "系列",
                  }),
                )
              : "分类与类型（共用来源）";

            return (
              <Paper key={columnKey} withBorder p="sm">
                <Text fw={600} mb="sm">
                  {columnTitle}
                </Text>
                <SchemaForm
                  key={`${columnKey}:${JSON.stringify(columnValues)}`}
                  schema={columnSchema}
                  prefix={isSeries ? "categories" : columnKey}
                  values={columnValues}
                  i18nPrefix="settings:fields.nfo_output"
                  actionsPlacement="affix"
                  fieldLayout="checkbox-grid"
                  onSave={(patch) => {
                    const fullCategory = isSeries
                      ? { ...categoryValues, ...patch }
                      : (() => {
                          const shared = { ...columnValues, ...patch };
                          return { ...categoryValues, genre: shared, tag: shared };
                        })();
                    onSave(activeKey, fullCategory);
                  }}
                  saving={saving}
                />
              </Paper>
            );
          })}
        </SimpleGrid>
      ) : (
        <SchemaForm
          key={`${activeKey}:${JSON.stringify(categoryValues)}`}
          schema={categorySchema}
          prefix={activeKey}
          values={categoryValues}
          i18nPrefix="settings:fields.nfo_output"
          actionsPlacement="affix"
          fieldLayout="checkbox-grid"
          onSave={(patch) => {
            const fullCategory = {
              ...categoryValues,
              ...patch,
            };
            onSave(activeKey, fullCategory);
          }}
          saving={saving}
        />
      )}
    </Stack>
  );
}

type PosterFaceCropSource =
  | "10mususume"
  | "1pondo"
  | "caribbeancom"
  | "pacopacomama"
  | "caribbeancompr"
  | "d2pass"
  | "heyzo";

const POSTER_FACE_CROP_SOURCES: PosterFaceCropSource[] = [
  "10mususume",
  "1pondo",
  "caribbeancom",
  "pacopacomama",
  "caribbeancompr",
  "d2pass",
  "heyzo",
];

const POSTER_FACE_CROP_SOURCE_LABELS: Record<PosterFaceCropSource, string> = {
  "10mususume": "10mususume",
  "1pondo": "1pondo",
  caribbeancom: "Caribbeancom",
  pacopacomama: "Pacopacomama",
  caribbeancompr: "Caribbeancompr",
  d2pass: "D2Pass",
  heyzo: "Heyzo",
};

function PosterFaceCropField({ name, form }: { name: string; form: SchemaFormInstance }) {
  const { t } = useTranslation("settings");
  const [expanded, setExpanded] = useState(false);

  return (
    <form.Field name={name}>
      {(field) => {
        const value =
          field.state.value && typeof field.state.value === "object"
            ? (field.state.value as { enabled?: boolean; sources?: string[] })
            : {};
        const enabled = value.enabled === true;
        const selected = Array.isArray(value.sources) ? value.sources : [];
        const selectedSet = new Set(selected);
        const update = (patch: { enabled?: boolean; sources?: string[] }) =>
          field.handleChange({ ...value, ...patch });

        return (
          <Stack gap="sm">
            <Group align="center" justify="space-between" wrap="nowrap">
              <Stack gap={2} style={{ minWidth: 0 }}>
                <Group gap="xs">
                  <Text fw={500}>{t("fields.scraping.poster_face_crop.enabled.label")}</Text>
                  <Popover position="right" withArrow>
                    <Popover.Target>
                      <Anchor component="button" type="button" size="xs" c="blue">
                        {t("fields.scraping.poster_face_crop.info")}
                      </Anchor>
                    </Popover.Target>
                    <Popover.Dropdown>
                      <Text size="sm" maw={360}>
                        {t("fields.scraping.poster_face_crop.help")}
                      </Text>
                    </Popover.Dropdown>
                  </Popover>
                </Group>
                <Text size="xs" c="dimmed">
                  {t("fields.scraping.poster_face_crop.description")}
                </Text>
              </Stack>
              <Switch
                checked={enabled}
                onChange={(event) => update({ enabled: event.currentTarget.checked })}
                aria-label={t("fields.scraping.poster_face_crop.enabled.label")}
              />
            </Group>

            <UnstyledButton
              type="button"
              onClick={() => setExpanded((current) => !current)}
              style={{ width: "100%" }}
            >
              <Group justify="space-between" wrap="nowrap">
                <Text size="sm" fw={500}>
                  {t("fields.scraping.poster_face_crop.sourceSelection", {
                    count: selected.length,
                  })}
                </Text>
                {expanded ? <IconChevronUp size={16} /> : <IconChevronDown size={16} />}
              </Group>
            </UnstyledButton>

            <Collapse expanded={expanded}>
              <Paper withBorder p="sm">
                <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
                  {POSTER_FACE_CROP_SOURCES.map((source) => (
                    <Checkbox
                      key={source}
                      label={POSTER_FACE_CROP_SOURCE_LABELS[source]}
                      checked={selectedSet.has(source)}
                      onChange={(event) => {
                        const next = new Set(selectedSet);
                        if (event.currentTarget.checked) next.add(source);
                        else next.delete(source);
                        update({
                          sources: POSTER_FACE_CROP_SOURCES.filter((item) => next.has(item)),
                        });
                      }}
                    />
                  ))}
                </SimpleGrid>
              </Paper>
            </Collapse>
          </Stack>
        );
      }}
    </form.Field>
  );
}

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function parseLitePan115FileId(template: string, sampleUrl: string): string {
  const placeholders = [...template.matchAll(/\{([^{}]+)\}/g)].map((match) => match[1]);
  if (
    !template.startsWith("/") ||
    placeholders.filter((item) => item === "file_id").length !== 1 ||
    placeholders.some((item) => !/^[A-Za-z_][A-Za-z0-9_]*$/.test(item)) ||
    template.includes("?") ||
    template.includes("#")
  ) {
    throw new Error("invalid-template");
  }

  const fileIdToken = "{file_id}";
  const templatePrefix = template.slice(0, template.indexOf(fileIdToken) + fileIdToken.length);
  const expression = templatePrefix
    .split(/(\{[A-Za-z_][A-Za-z0-9_]*\})/g)
    .map((part) => {
      const placeholder = part.match(/^\{([A-Za-z_][A-Za-z0-9_]*)\}$/);
      if (!placeholder) return escapeRegex(part);
      return placeholder[1] === "file_id" ? "(?<fileId>[^/]+)" : "[^/]+";
    })
    .join("");
  const input = sampleUrl.trim();
  const pathname = decodeURIComponent(
    input.startsWith("/") ? input.split(/[?#]/, 1)[0] : new URL(input).pathname,
  );
  const match = pathname.match(new RegExp("^" + expression));
  const segment = match?.groups?.fileId;
  if (!segment) throw new Error("path-mismatch");
  if (/^\d+$/.test(segment)) return segment;

  const base64 = segment.replace(/-/g, "+").replace(/_/g, "/");
  const decoded = atob(base64.padEnd(Math.ceil(base64.length / 4) * 4, "="));
  if (!/^\d+$/.test(decoded)) throw new Error("invalid-file-id");
  return decoded;
}

function LitePanStrmPathTemplateField({ name, form }: { name: string; form: SchemaFormInstance }) {
  const { t } = useTranslation("settings");
  const [sampleUrl, setSampleUrl] = useState("");
  const [preview, setPreview] = useState<string | null>(null);
  const [testError, setTestError] = useState(false);

  return (
    <form.Field name={name}>
      {(field) => {
        const template = String(field.state.value ?? "");
        return (
          <Stack gap="sm">
            <Group align="center" gap="xs">
              <Text fw={500}>{t("fields.scraping.litepan_strm_path_template.label")}</Text>
              <Popover position="right" withArrow>
                <Popover.Target>
                  <Anchor component="button" type="button" size="xs" c="blue">
                    {t("litepanStrm.ruleInfo")}
                  </Anchor>
                </Popover.Target>
                <Popover.Dropdown>
                  <Text size="sm" maw={380}>
                    {t("litepanStrm.help")}
                  </Text>
                </Popover.Dropdown>
              </Popover>
            </Group>
            <Text size="xs" c="dimmed">
              {t("fields.scraping.litepan_strm_path_template.description")}
            </Text>
            <TextInput
              value={template}
              onChange={(event) => {
                field.handleChange(event.currentTarget.value);
                setPreview(null);
                setTestError(false);
              }}
              placeholder="/api/strm/play/{account_id}/{file_id}"
              spellCheck={false}
            />
            <TextInput
              label={t("litepanStrm.sampleUrl")}
              value={sampleUrl}
              onChange={(event) => {
                setSampleUrl(event.currentTarget.value);
                setPreview(null);
                setTestError(false);
              }}
              placeholder="/api/strm/play/1/MzM5MDY5MzM4MjgxNDY5Njc5OA"
              spellCheck={false}
            />
            <Group justify="space-between" align="center">
              <Button
                size="xs"
                variant="light"
                disabled={!sampleUrl.trim()}
                onClick={() => {
                  try {
                    setPreview(parseLitePan115FileId(template, sampleUrl.trim()));
                    setTestError(false);
                  } catch {
                    setPreview(null);
                    setTestError(true);
                  }
                }}
              >
                {t("litepanStrm.testRule")}
              </Button>
              {preview ? (
                <Text size="sm" c="green">
                  {t("litepanStrm.extractedId", { id: preview })}
                </Text>
              ) : testError ? (
                <Text size="sm" c="red">
                  {t("litepanStrm.parseFailed")}
                </Text>
              ) : null}
            </Group>
          </Stack>
        );
      }}
    </form.Field>
  );
}

const scrapingFieldRenderers: NonNullable<Parameters<typeof SchemaForm>[0]["fieldRenderers"]> = {
  poster_face_crop: ({ name, form }) => <PosterFaceCropField name={name} form={form} />,
  litepan_strm_path_template: ({ name, form }) => (
    <LitePanStrmPathTemplateField name={name} form={form} />
  ),
};

export const Route = createFileRoute("/settings")({
  validateSearch: settingsSearchSchema,
  component: SettingsPage,
});

function SettingsPage() {
  const { t } = useTranslation("settings");
  const { section } = Route.useSearch();
  const navigate = Route.useNavigate();
  const narrow = useNarrowViewport("md");
  const { data: schema, isLoading: schemaLoading, error: schemaError } = useConfigSchema();
  const { data: values, isLoading: valuesLoading, error: valuesError } = useConfig();
  const saveMutation = useUpdateConfig();
  const [testingMediaServer, setTestingMediaServer] = useState(false);

  async function testMediaServer() {
    const mediaServer = (values as Record<string, unknown> | undefined)?.media_server;
    if (!mediaServer) return;
    setTestingMediaServer(true);
    try {
      const response = await apiFetch("/api/config/media-server/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(mediaServer),
      });
      const result = (await response.json().catch(() => ({}))) as {
        detail?: string;
        people_count?: number;
      };
      if (!response.ok) throw new Error(result.detail ?? `HTTP ${response.status}`);
      notifications.show({
        message: t("mediaServer.testSuccess", { count: result.people_count ?? 0 }),
        color: "green",
      });
    } catch (err) {
      notifications.show({
        message: extractErrorMessage(err, t("mediaServer.testFailed")),
        color: "red",
      });
    } finally {
      setTestingMediaServer(false);
    }
  }

  const resolvedSchema = useMemo(() => (schema ? resolveSchema(schema, schema) : null), [schema]);

  const sectionKeys = useMemo(() => {
    if (!resolvedSchema?.properties) return [];
    const keys = Object.entries(resolvedSchema.properties)
      .filter(([, value]) => typeof value !== "boolean" && !isHidden(value))
      .map(([key]) => key);
    const scrapingIndex = keys.indexOf("scraping");
    if (scrapingIndex < 0) return [...keys, NUMBER_MAPPING_SECTION];
    return [
      ...keys.slice(0, scrapingIndex + 1),
      NUMBER_MAPPING_SECTION,
      ...keys.slice(scrapingIndex + 1),
    ];
  }, [resolvedSchema]);

  const currentSection =
    (section && sectionKeys.includes(section) ? section : sectionKeys[0]) ?? null;

  const loading = schemaLoading || valuesLoading;
  const error = schemaError ?? valuesError;

  return (
    <Stack gap="md" pb={160}>
      <Title order={2}>{t("title")}</Title>

      {loading && (
        <Center py="xl">
          <Loader size="sm" />
        </Center>
      )}

      {error && (
        <Alert icon={<IconAlertCircle size={18} />} color="red" variant="light">
          {extractErrorMessage(error, t("config.loadError"))}
        </Alert>
      )}

      {!loading && !error && resolvedSchema && values && currentSection && (
        <Group align="flex-start" gap="lg" wrap={narrow ? "wrap" : "nowrap"}>
          {narrow ? (
            // 窄屏侧栏与表单无法并排: 220px 固定导航会把字段压到几十像素宽.
            <Select
              w="100%"
              allowDeselect={false}
              value={currentSection}
              onChange={(key) => {
                if (key) void navigate({ search: { section: key } });
              }}
              data={sectionKeys.map((key) => ({
                value: key,
                // Schema 顶层分组名运行时才知, 动态表单例外.
                label: t(`tabs.${key}` as never, { defaultValue: key }),
              }))}
            />
          ) : (
            <Paper withBorder p="xs" w={220} style={{ position: "sticky", top: 12, flexShrink: 0 }}>
              <Stack gap={4}>
                {sectionKeys.map((key) => (
                  <NavLink
                    key={key}
                    // Schema 顶层分组名运行时才知, 动态表单例外.
                    label={t(`tabs.${key}` as never, { defaultValue: key })}
                    active={currentSection === key}
                    onClick={() => void navigate({ search: { section: key } })}
                    variant="filled"
                    style={{ borderRadius: "var(--mantine-radius-md)" }}
                  />
                ))}
              </Stack>
            </Paper>
          )}

          <Box style={{ flex: 1, minWidth: 0 }}>
            {sectionKeys.map((key) => {
              if (key !== currentSection) return null;
              if (key === NUMBER_MAPPING_SECTION) {
                return (
                  <NumberMappingRules
                    key={key}
                    numberMappingRules={
                      values.scraping?.number_mapping_rules ?? EMPTY_NUMBER_MAPPING_RULES
                    }
                    uncollectedNumberMappingRules={
                      values.scraping?.uncollected_number_mapping_rules ?? EMPTY_NUMBER_MAPPING_RULES
                    }
                    saving={saveMutation.isPending}
                    onSave={async (rules) => {
                      await saveMutation.mutateAsync({
                        body: {
                          scraping: {
                            number_mapping_rules: rules,
                            uncollected_number_mapping_rules: rules,
                          },
                        },
                      });
                    }}
                  />
                );
              }
              const sectionSchema = resolvedSchema.properties?.[key];
              if (!sectionSchema || typeof sectionSchema === "boolean") return null;
              // Schema 顶层 key 运行时才知; 桥接到按 section 切分的表单 values.
              const sectionValues = (values as Record<string, Record<string, unknown>>)[key] ?? {};

              return (
                <Paper key={key} withBorder p="md">
                  <Text fw={600} mb="md">
                    {/* Schema 顶层分组名运行时才知, 动态表单例外. */}
                    {t(`tabs.${key}` as never, { defaultValue: key })}
                  </Text>

                  {key === "nfo_output" ? (
                    <NfoOutputSettings
                      schema={sectionSchema}
                      values={sectionValues}
                      saving={saveMutation.isPending}
                      onSave={(categoryKey, fullCategory) =>
                        saveMutation.mutate({
                          body: {
                            nfo_output: {
                              [categoryKey]: fullCategory,
                            },
                          },
                        })
                      }
                    />
                  ) : (
                    <>
                      {key === "media_server" ? (
                        <Group justify="flex-end" mb="md">
                          <Button
                            size="sm"
                            variant="light"
                            leftSection={<IconPlugConnected size={16} />}
                            loading={testingMediaServer}
                            onClick={() => void testMediaServer()}
                          >
                            {t("mediaServer.testConnection")}
                          </Button>
                        </Group>
                      ) : null}

                      <SchemaForm
                        schema={sectionSchema}
                        prefix={key}
                        values={sectionValues}
                        i18nPrefix="settings:fields"
                        actionsPlacement="affix"
                        fieldActions={key === "scraping" ? scrapingFieldActions : undefined}
                        fieldRenderers={key === "scraping" ? scrapingFieldRenderers : undefined}
                        onSave={async (patch) => {
                          const saved = await saveMutation.mutateAsync({ body: { [key]: patch } });
                          return (saved as unknown as Record<string, Record<string, unknown>>)[key];
                        }}
                        saving={saveMutation.isPending}
                      />
                    </>
                  )}
                </Paper>
              );
            })}
          </Box>
        </Group>
      )}
    </Stack>
  );
}

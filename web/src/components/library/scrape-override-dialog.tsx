import {
  Alert,
  Box,
  Button,
  Card,
  Group,
  Image,
  Input,
  Modal,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
} from "@mantine/core";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { ContentType, MediaFileResponse } from "@/client/types.gen";
import { EnumToggle } from "@/components/common/enum-toggle";
import { apiFetch } from "@/lib/api-token";
import { CONTENT_TYPES } from "@/lib/exhaustive-maps";

const CONTENT_TYPE_OPTIONS = ["", ...CONTENT_TYPES] as const;

function padTimePart(part: number): string {
  return String(part).padStart(2, "0");
}

type ContentTypeChoice = (typeof CONTENT_TYPE_OPTIONS)[number];

interface ScrapeOverrideDialogProps {
  target: MediaFileResponse | null;
  initialNumber: string;
  initialWestern: boolean;
  saving: boolean;
  onClose: () => void;
  onSubmit: (
    number: string,
    libraryNumber: string,
    contentType: ContentType | undefined,
    theporndbUuid: string | undefined,
  ) => void;
}

export function ScrapeOverrideDialog({
  target,
  initialNumber,
  initialWestern,
  saving,
  onClose,
  onSubmit,
}: ScrapeOverrideDialogProps) {
  const { t } = useTranslation(["library", "common"]);

  return (
    <Modal opened={target != null} onClose={onClose} title={t("scrapeOverride.title")} size="lg">
      {target != null && (
        <ScrapeOverrideForm
          key={target.id}
          initialNumber={initialNumber}
          initialWestern={initialWestern}
          saving={saving}
          onClose={onClose}
          onSubmit={onSubmit}
        />
      )}
    </Modal>
  );
}

function ScrapeOverrideForm({
  initialNumber,
  initialWestern,
  saving,
  onClose,
  onSubmit,
}: {
  initialNumber: string;
  initialWestern: boolean;
  saving: boolean;
  onClose: () => void;
  onSubmit: (
    number: string,
    libraryNumber: string,
    contentType: ContentType | undefined,
    theporndbUuid: string | undefined,
  ) => void;
}) {
  const { t } = useTranslation(["library", "common"]);
  const [number, setNumber] = useState(initialNumber);
  const [libraryNumber, setLibraryNumber] = useState(initialNumber);
  const [contentType, setContentType] = useState<ContentTypeChoice>("");
  const [theporndbUuid, setTheporndbUuid] = useState("");
  const initialSearch = initialWestern
    ? splitSceneSearch(initialNumber)
    : { title: "", studio: "", date: "" };
  const [sceneQuery, setSceneQuery] = useState(initialSearch.title);
  const [sceneStudio, setSceneStudio] = useState(initialSearch.studio);
  const [sceneDate, setSceneDate] = useState(initialSearch.date);
  const showWesternSearch = contentType === "western";
  const [sceneError, setSceneError] = useState<string | null>(null);
  const sceneSearch = useMutation({
    mutationFn: async () => {
      // 即使输入为空也把请求交给服务端: 服务端先清空上一轮缓存, 再返回参数错误.
      const response = await apiFetch("/api/theporndb-scenes/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: sceneQuery.trim(),
          studio: sceneStudio.trim(),
          date: sceneDate.trim(),
        }),
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail ?? response.statusText);
      }
      return response.json() as Promise<{ items: SceneSearchItem[] }>;
    },
    onError: (error) => setSceneError(error.message),
    onSuccess: () => setSceneError(null),
  });
  const trimmed = number.trim();
  const trimmedLibraryNumber = libraryNumber.trim();
  const trimmedThePornDBUuid = theporndbUuid.trim();

  return (
    <Stack>
      <TextInput
        label={t("scrapeOverride.number")}
        placeholder={t("scrapeOverride.numberPlaceholder")}
        value={number}
        onChange={(event) => setNumber(event.currentTarget.value)}
        data-autofocus
      />
      {contentType !== "" && contentType !== "western" && (
        <TextInput
          label="片库番号"
          placeholder="刮削完成后用于片库 Metadata 的番号"
          value={libraryNumber}
          onChange={(event) => setLibraryNumber(event.currentTarget.value)}
        />
      )}
      <Input.Wrapper
        label={t("scrapeOverride.contentType")}
        description={t("scrapeOverride.contentTypeHint")}
      >
        <EnumToggle
          fullWidth
          options={CONTENT_TYPE_OPTIONS}
          value={contentType}
          onChange={setContentType}
          getLabel={(value) =>
            value === ""
              ? t("scrapeOverride.contentTypeAuto")
              : t(`scrapeOverride.contentTypes.${value}`)
          }
        />
      </Input.Wrapper>
      {contentType === "western" && (
        <TextInput
          label={t("scrapeOverride.theporndbUuid")}
          placeholder={t("scrapeOverride.theporndbUuidPlaceholder")}
          value={theporndbUuid}
          onChange={(event) => setTheporndbUuid(event.currentTarget.value)}
        />
      )}
      {showWesternSearch && (
        <Stack gap="xs">
          <Text fw={600}>{t("scrapeOverride.sceneSearch.title")}</Text>
          <Group align="end" gap="xs" wrap="nowrap">
            <TextInput
              style={{ flex: 1, minWidth: 0 }}
              label={t("scrapeOverride.sceneSearch.titleField")}
              placeholder={t("scrapeOverride.sceneSearch.queryPlaceholder")}
              value={sceneQuery}
              onChange={(event) => setSceneQuery(event.currentTarget.value)}
            />
            <TextInput
              style={{ flex: 1, minWidth: 0 }}
              label={t("scrapeOverride.sceneSearch.studioField")}
              placeholder={t("scrapeOverride.sceneSearch.studioPlaceholder")}
              value={sceneStudio}
              onChange={(event) => setSceneStudio(event.currentTarget.value)}
            />
            <TextInput
              style={{ flex: 1, minWidth: 0 }}
              label={t("scrapeOverride.sceneSearch.date")}
              placeholder="YYYY.MM.DD"
              value={sceneDate}
              onChange={(event) => setSceneDate(event.currentTarget.value)}
            />
            <Button
              size="sm"
              px="xs"
              style={{ flex: "0 0 64px", marginInlineStart: 4 }}
              loading={sceneSearch.isPending}
              onClick={() => {
                sceneSearch.reset();
                setSceneError(null);
                sceneSearch.mutate();
              }}
            >
              {t("scrapeOverride.sceneSearch.search")}
            </Button>
          </Group>
          {sceneError && <Alert color="red">{sceneError}</Alert>}
          {sceneSearch.isSuccess && sceneSearch.data.items.length === 0 && (
            <Text c="dimmed" size="sm">
              {t("scrapeOverride.sceneSearch.noResults")}
            </Text>
          )}
          {sceneSearch.data?.items && sceneSearch.data.items.length > 0 && (
            <Box
              style={{
                maxHeight: sceneSearch.data.items.length > 4 ? 460 : undefined,
                overflowY: sceneSearch.data.items.length > 4 ? "auto" : undefined,
                overscrollBehavior: "contain",
              }}
            >
              <SimpleGrid cols={2} spacing="sm">
                {sceneSearch.data.items.map((scene) => (
                  <Card key={scene.id} withBorder padding="xs" radius="sm">
                    <UnstyledButton
                      onClick={() => setTheporndbUuid(scene.id)}
                      aria-label={t("scrapeOverride.sceneSearch.select", {
                        title: scene.title,
                      })}
                    >
                      <Image src={scene.image ?? undefined} h={112} fit="cover" fallbackSrc="" />
                    </UnstyledButton>
                    <Text size="sm" fw={600} lineClamp={1} title={scene.title}>
                      {scene.title || "—"}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {t("scrapeOverride.sceneSearch.dateLabel")}: {scene.date || "—"}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {t("scrapeOverride.sceneSearch.studio")}: {scene.studio || "—"}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {t("scrapeOverride.sceneSearch.duration")}:{" "}
                      {formatSceneDuration(scene.duration)}
                    </Text>
                    <Text size="xs" c="dimmed" lineClamp={1} title={scene.id}>
                      UUID:{" "}
                      {scene.id.length > 12
                        ? `${scene.id.slice(0, 8)}…${scene.id.slice(-4)}`
                        : scene.id}
                    </Text>
                  </Card>
                ))}
              </SimpleGrid>
            </Box>
          )}
        </Stack>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose} disabled={saving}>
          {t("common:actions.cancel")}
        </Button>
        <Button
          loading={saving}
          disabled={
            trimmed === "" ||
            (contentType !== "" && contentType !== "western" && trimmedLibraryNumber === "")
          }
          onClick={() =>
            onSubmit(
              trimmed,
              contentType === "" || contentType === "western" ? trimmed : trimmedLibraryNumber,
              contentType === "" ? undefined : contentType,
              contentType === "western" && trimmedThePornDBUuid !== ""
                ? trimmedThePornDBUuid
                : undefined,
            )
          }
        >
          {t("scrapeOverride.submit")}
        </Button>
      </Group>
    </Stack>
  );
}

type SceneSearchItem = {
  id: string;
  title: string;
  date: string;
  duration: number | null;
  studio: string;
  image: string | null;
};

function splitSceneSearch(value: string): { title: string; studio: string; date: string } {
  // parse_file_info 已把 WESTERN 日期番号规范化为「制作商.YY.MM.DD」；
  // 只拆最后三个日期段, 制作商中的空格、大小写和句点全部保留.
  const match = value.trim().match(/^(.+)\.(\d{2})\.(\d{2})\.(\d{2})$/);
  if (!match) return { title: "", studio: "", date: "" };
  return {
    title: "",
    studio: match[1]!,
    date: `20${match[2]}.${match[3]}.${match[4]}`,
  };
}

function formatSceneDuration(value: number | null): string {
  if (typeof value !== "number" || value <= 0) return "—";
  const totalSeconds = Math.floor(value);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  return hours > 0
    ? `${padTimePart(hours)}:${padTimePart(minutes)}:${padTimePart(seconds)}`
    : `${padTimePart(minutes)}:${padTimePart(seconds)}`;
}

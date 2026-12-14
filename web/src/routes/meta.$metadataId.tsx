import {
  ActionIcon,
  Alert,
  Badge,
  Box,
  Button,
  Card,
  Group,
  Input,
  Loader,
  Menu,
  Modal,
  SimpleGrid,
  Skeleton,
  Stack,
  Text,
  Title,
  Tooltip,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import {
  IconAlertCircle,
  IconCalendar,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconCrop,
  IconExternalLink,
  IconFolders,
  IconGitMerge,
  IconLock,
  IconLockOpen,
  IconLanguage,
  IconPencil,
  IconPhoto,
  IconPhotoOff,
  IconPlayerPlay,
  IconRefresh,
  IconStar,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { Suspense, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { z } from "zod";
import {
  batchMetadataUserTagsMutation,
  createUserTagsMutation,
  deleteMetadataMutation,
  getMetadataOptions,
  getMetadataQueryKey,
  listFacetsOptions,
  listFacetsQueryKey,
  listMetadataQueryKey,
  setMetadataLocksMutation,
  submitTaskMutation,
  updateMetadataMutation,
} from "@/client/@tanstack/react-query.gen";
import { getMetadataSchema, listMetadata } from "@/client/sdk.gen";
import type { MetadataField, MetadataResponse } from "@/client/types.gen";
import { FacetBadge } from "@/components/media/facet-badge";
import { LockChip, LockToggle, type LockProps } from "@/components/media/field-lock";
import { UserTagActions } from "@/components/media/user-tag-add";
import { VrBadge } from "@/components/media/vr-badge";
import { FanartLightbox, FanartStrip } from "@/components/media/fanart-lightbox";
import { FilePhaseBadges, FilePhaseOverlay } from "@/components/media/file-phase-badges";
import { OverlayChip, OverlayChipLabel } from "@/components/media/overlay-chip";
import { VrOverlayChip } from "@/components/media/vr-badge";
import { PosterCropDialog } from "@/components/media/poster-crop-dialog";
import { MergeDialog } from "@/components/metadata/merge-dialog";
import { RuntimeField } from "@/components/metadata/runtime-field";
import { FieldChrome } from "@/components/schema-form/fields/field-chrome";
import {
  type JSONSchemaObject,
  type SchemaFormInstance,
  resolveSchema,
} from "@/components/schema-form/schema";
import { SchemaForm } from "@/components/schema-form/schema-form";
import { extractErrorMessage } from "@/lib/api-error";
import { apiFetch } from "@/lib/api-token";
import { confirm } from "@/lib/confirm";
import { USER_TAG_FACET_LIST } from "@/lib/facets";
import { FIELD_LABEL_KEY, LOCKABLE_FIELDS } from "@/lib/media/metadata-fields";
import { metaSearchSchema, metadataListQueryFromSearch } from "@/lib/media/browse";
import { fetchAllPaginatedIds, METADATA_NAVIGATION_PAGE_SIZE } from "@/lib/media/paginated-ids";
import { formatReleaseYearMonth } from "@/lib/format-release";
import { isRecord, proxyImageUrl } from "@/lib/utils";
import { displaySourceName } from "@/lib/source-display";
import { ProxyImage } from "@/components/media/proxy-image";
import { CommentSection } from "@/components/media/comment-section";
import { PlaybackPanel } from "@/components/media/playback-panel";
import { LazyPlaybackPlayer } from "@/components/media/playback-player-lazy";
import type { SeekRequest } from "@/components/media/playback-player";

/**
 * `t` 是评论时间戳跳转的目标秒数: 写进地址栏以便分享与刷新后定位, 因此可以非整数以外的任何值
 * 都按未提供处理.
 */
const metaDetailSearchSchema = metaSearchSchema.extend({
  t: z.coerce.number().int().min(0).optional().catch(undefined),
});

function ReleaseField({ name, form }: { name: string; form: SchemaFormInstance }) {
  const { t } = useTranslation("metadata");
  const id = useId();

  return (
    <form.Field name={name}>
      {(field) => (
        <FieldChrome label={t("editor.release.label")} htmlFor={id}>
          <Input
            id={id}
            value={(field.state.value as string | null) ?? ""}
            placeholder="2000-01-01"
            onChange={(event) => field.handleChange(event.currentTarget.value || null)}
          />
        </FieldChrome>
      )}
    </form.Field>
  );
}

const metadataFieldRenderers: NonNullable<Parameters<typeof SchemaForm>[0]["fieldRenderers"]> = {
  release: ({ name, form }) => <ReleaseField name={name} form={form} />,
  runtime: ({ name, form }) => <RuntimeField name={name} form={form} />,
};

export const Route = createFileRoute("/meta/$metadataId")({
  validateSearch: metaDetailSearchSchema,
  component: TitleDetailPage,
});

function formatRuntime(value?: string | null): string | null {
  return value && /^\d{2,}:[0-5]\d:[0-5]\d$/.test(value) ? value : null;
}
/**
 * 预告片地址的媒体类型.
 * 来源给出的地址大多是直链 MP4, 少数是 HLS 播放列表. 判据只取路径后缀, 并且偏向直链: 误判为 HLS 会把可以
 * 直接播放的地址交给 hls.js (经 XHR 取分片, 需要上游允许跨源), 漏判在 Android 与 iOS 上仍由内核原生播放.
 */
function trailerKind(url: string): "video" | "hls" {
  try {
    return new URL(url).pathname.toLowerCase().endsWith(".m3u8") ? "hls" : "video";
  } catch {
    // 地址不能解析时按直链处理.
    return "video";
  }
}

function FieldBlock({
  label,
  children,
  lock,
  action,
  alignValue = false,
}: {
  label: string;
  children: ReactNode;
  lock?: LockProps<MetadataField>;
  action?: ReactNode;
  alignValue?: boolean;
}) {
  return (
    <div>
      <Group gap={4} wrap="nowrap" align="center">
        <Text size="xs" c="dimmed">
          {label}
        </Text>
        {lock && <LockToggle {...lock} />}
        {action}
      </Group>
      <div
        style={alignValue ? { display: "flex", alignItems: "center", minHeight: 24 } : undefined}
      >
        {children}
      </div>
    </div>
  );
}

// 中日文成对字段共享一个锁控件; 写入时仍展开为后端现有的两个字段锁.
function pairedLockFields(field: MetadataField): MetadataField[] {
  if (field === "title" || field === "original_title") return ["title", "original_title"];
  if (field === "plot" || field === "original_plot") return ["plot", "original_plot"];
  return [field];
}

function TitleDetailPage() {
  const { metadataId } = Route.useParams();
  const { t } = useTranslation(["metadata", "library", "common"]);
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [editOpen, setEditOpen] = useState(false);
  const [plotDialog, setPlotDialog] = useState<"plot" | "original_plot" | null>(null);
  const plotTextRef = useRef<HTMLParagraphElement>(null);
  const originalPlotTextRef = useRef<HTMLParagraphElement>(null);
  const [plotOverflow, setPlotOverflow] = useState(false);
  const [originalPlotOverflow, setOriginalPlotOverflow] = useState(false);
  const [mergeOpen, setMergeOpen] = useState(false);
  const [cropOpen, setCropOpen] = useState(false);
  const coverUploadRef = useRef<HTMLInputElement>(null);
  const posterUploadRef = useRef<HTMLInputElement>(null);
  const [uploadingImage, setUploadingImage] = useState<"cover" | "poster" | null>(null);
  const [translatingField, setTranslatingField] = useState<"title" | "plot" | null>(null);
  const [coverLightboxOpen, coverLightbox] = useDisclosure(false);
  const [playingTrailer, setPlayingTrailer] = useState(false);
  // 播放失败的预告片地址: 只对该地址有效, 记录之外 (条目切换或重新刮削换了地址) 一律不算失败.
  const [failedTrailerUrl, setFailedTrailerUrl] = useState<string | null>(null);
  const [coverBroken, setCoverBroken] = useState(false);
  const [posterBroken, setPosterBroken] = useState(false);
  // 评论时间戳的跳转: 本地请求负责即时响应 (同一秒连点也要重新触发), 地址栏的 `t` 负责分享与刷新定位.
  const [seekRequest, setSeekRequest] = useState<SeekRequest | null>(null);
  const [canSeek, setCanSeek] = useState(false);
  const seekFromUrlRef = useRef<number | null>(null);
  // 跳转请求在处理之后会被清空, 因此 nonce 不能取自请求本身: 每次都从 1 重新计数时, 播放器会把
  // 新请求当成已处理的那一条而忽略. 计数只增不减, 见 `SeekRequest`.
  const seekNonceRef = useRef(0);
  const browseSearch = Route.useSearch();
  const { t: urlSeekSeconds, ...librarySearch } = browseSearch;

  useEffect(() => {
    if (urlSeekSeconds == null || seekFromUrlRef.current === urlSeekSeconds) {
      return;
    }
    seekFromUrlRef.current = urlSeekSeconds;
    seekNonceRef.current += 1;
    setSeekRequest({ seconds: urlSeekSeconds, nonce: seekNonceRef.current });
  }, [urlSeekSeconds]);

  const requestSeek = useCallback(
    (seconds: number) => {
      seekFromUrlRef.current = seconds;
      seekNonceRef.current += 1;
      setSeekRequest({ seconds, nonce: seekNonceRef.current });
      // replace: 时间戳是定位而不是导航, 不该在历史里堆一串记录.
      // resetScroll: 路由默认在位置提交后把页面滚动到顶部, 与定位的语义冲突; 滚动由播放器按需调整.
      void navigate({
        to: "/meta/$metadataId",
        params: { metadataId },
        search: (prev) => ({ ...metaSearchSchema.parse(prev), t: seconds }),
        replace: true,
        resetScroll: false,
      });
    },
    [metadataId, navigate],
  );

  const id = Number(metadataId);
  const validId = Number.isInteger(id) && id > 0;
  const metadataBrowseQuery = useMemo(
    () => metadataListQueryFromSearch(librarySearch),
    [librarySearch],
  );
  const {
    data: metadataNavigation,
    isError: metadataNavigationError,
    refetch: refetchMetadataNavigation,
  } = useQuery({
    queryKey: ["metadata-navigation", metadataBrowseQuery],
    queryFn: () =>
      fetchAllPaginatedIds(async (offset, limit) => {
        const { data: page } = await listMetadata({
          query: { ...metadataBrowseQuery, offset, limit },
          throwOnError: true,
        });
        return page;
      }, METADATA_NAVIGATION_PAGE_SIZE),
    enabled: validId,
  });
  const currentMetadataIndex = metadataNavigation?.ids.indexOf(id) ?? -1;
  // Prefetch neighboring detail records so switching does not flash a loading/list view.
  useEffect(() => {
    if (!metadataNavigation || currentMetadataIndex < 0) return;
    const adjacentIds = [
      metadataNavigation.ids[currentMetadataIndex - 1],
      metadataNavigation.ids[currentMetadataIndex + 1],
    ].filter((candidateId): candidateId is number => candidateId != null);
    for (const adjacentMetadataId of adjacentIds) {
      void queryClient.prefetchQuery({
        ...getMetadataOptions({ path: { metadata_id: adjacentMetadataId } }),
        staleTime: 30_000,
      });
    }
  }, [metadataNavigation, currentMetadataIndex, queryClient]);
  const navigateToMetadataIndex = useCallback(
    (index: number) => {
      if (editOpen) return;
      const targetId = metadataNavigation?.ids[index];
      if (targetId == null) return;
      void navigate({
        to: "/meta/$metadataId",
        params: { metadataId: String(targetId) },
        search: librarySearch,
      });
    },
    [editOpen, librarySearch, metadataNavigation, navigate],
  );

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      if (
        event.defaultPrevented ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey
      ) {
        return;
      }
      if (editOpen) return;
      const target = event.target;
      if (
        target instanceof HTMLElement &&
        (target.isContentEditable ||
          target.closest("input, textarea, select, [contenteditable=true], [role=textbox]"))
      ) {
        return;
      }
      const nextIndex = currentMetadataIndex + (event.key === "ArrowLeft" ? -1 : 1);
      if (nextIndex < 0 || nextIndex >= (metadataNavigation?.ids.length ?? 0)) return;
      event.preventDefault();
      navigateToMetadataIndex(nextIndex);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [currentMetadataIndex, editOpen, metadataNavigation, navigateToMetadataIndex]);
  const [prevId, setPrevId] = useState(id);
  if (id !== prevId) {
    setPrevId(id);
    setPlayingTrailer(false);
    setCoverBroken(false);
    setPosterBroken(false);
  }

  const { data, isLoading, isError } = useQuery({
    ...getMetadataOptions({ path: { metadata_id: id } }),
    enabled: validId,
  });

  const invalidateDetail = () => {
    void queryClient.invalidateQueries({
      queryKey: getMetadataQueryKey({ path: { metadata_id: id } }),
    });
  };

  const handleImageUpload = async (kind: "cover" | "poster", file?: File) => {
    if (!file) return;
    setUploadingImage(kind);
    try {
      const form = new FormData();
      form.append("file", file);
      const response = await apiFetch(`/api/metadata/${id}/images/${kind}`, {
        method: "POST",
        body: form,
      });
      if (!response.ok) {
        let message = t("common:toast.operationFailed");
        try {
          const payload = (await response.json()) as { detail?: string };
          if (payload.detail) message = payload.detail;
        } catch {
          // Keep the generic error when the response is not JSON.
        }
        throw new Error(message);
      }
      notifications.show({
        message:
          kind === "cover" ? t("detail.uploadCoverSuccess") : t("detail.uploadPosterSuccess"),
        color: "blue",
      });
      invalidateDetail();
    } catch (err) {
      notifications.show({
        message: err instanceof Error ? err.message : t("common:toast.operationFailed"),
        color: "red",
      });
    } finally {
      setUploadingImage(null);
      if (kind === "cover" && coverUploadRef.current) coverUploadRef.current.value = "";
      if (kind === "poster" && posterUploadRef.current) posterUploadRef.current.value = "";
    }
  };

  async function handleManualTranslate(field: "title" | "plot") {
    if (translatingField) return;
    setTranslatingField(field);
    try {
      const response = await apiFetch(`/api/metadata/${id}/translate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ field }),
      });
      if (!response.ok) {
        let message = t("common:toast.operationFailed");
        try {
          const payload = (await response.json()) as { detail?: string };
          if (payload.detail) message = payload.detail;
        } catch {
          // Keep the generic error when the response is not JSON.
        }
        throw new Error(message);
      }
      notifications.show({ message: t("detail.manualTranslateSuccess"), color: "blue" });
      invalidateDetail();
    } catch (err) {
      notifications.show({
        message: err instanceof Error ? err.message : t("common:toast.operationFailed"),
        color: "red",
      });
    } finally {
      setTranslatingField(null);
    }
  }

  function manualTranslateAction(field: "title" | "plot", label: string) {
    return (
      <Box style={{ flexShrink: 0 }}>
        <Tooltip label={label}>
          <ActionIcon
            variant="subtle"
            size="xs"
            color="blue"
            aria-label={label}
            loading={translatingField === field}
            disabled={translatingField !== null}
            onClick={() => void handleManualTranslate(field)}
          >
            <IconLanguage size={14} />
          </ActionIcon>
        </Tooltip>
      </Box>
    );
  }

  const scrapeMutation = useMutation({
    ...submitTaskMutation(),
    onSuccess: () => {
      notifications.show({ message: t("common:toast.scrapeStarted"), color: "blue" });
      void queryClient.invalidateQueries({ queryKey: listMetadataQueryKey() });
    },
    onError: (err) =>
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      }),
  });

  const deleteMutation = useMutation({
    ...deleteMetadataMutation(),
    onSuccess: () => {
      notifications.show({ message: t("common:toast.metadataDeleted"), color: "blue" });
      void queryClient.invalidateQueries({ queryKey: listMetadataQueryKey() });
      void navigate({ to: "/meta", search: librarySearch });
    },
    onError: (err) =>
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      }),
  });

  async function handleDelete() {
    const ok = await confirm({
      title: t("common:actions.delete"),
      message: t("confirmDelete", { id }),
      confirmLabel: t("common:actions.delete"),
    });
    if (!ok) return;
    deleteMutation.mutate({ path: { metadata_id: id } });
  }

  const { data: userTagOptions } = useQuery(listFacetsOptions(USER_TAG_FACET_LIST));
  const { data: rawSchema } = useQuery({
    queryKey: ["metadata-schema"],
    queryFn: async () => {
      const { data: schemaData } = await getMetadataSchema();
      // OpenAPI schema 运行时对象 → Schema 表单内部类型.
      return schemaData as JSONSchemaObject;
    },
  });
  const editSchema = useMemo(
    () => (rawSchema ? resolveSchema(rawSchema, rawSchema) : null),
    [rawSchema],
  );

  const updateMutation = useMutation({
    ...updateMetadataMutation(),
    onSuccess: () => {
      notifications.show({ message: t("common:toast.metadataUpdated"), color: "blue" });
      setEditOpen(false);
      invalidateDetail();
      void queryClient.invalidateQueries({ queryKey: listMetadataQueryKey() });
    },
    onError: (err) =>
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      }),
  });

  const ensureTagsMutation = useMutation(createUserTagsMutation());
  const applyTagsMutation = useMutation(batchMetadataUserTagsMutation());

  const [pendingLock, setPendingLock] = useState<MetadataField | null>(null);
  const [lockTarget, setLockTarget] = useState<{ id: number; fields: MetadataField[] } | null>(
    null,
  );
  // 锁写入串行化: 在途点击合并为最后目标, 结算后补发.
  const queuedLocksRef = useRef<{ id: number; fields: MetadataField[] } | null>(null);
  const lockMutation = useMutation({
    ...setMetadataLocksMutation(),
    onSuccess: async (_data, variables) => {
      // 失效按本次请求的条目; 等重取完成再撤销乐观显示, 避免图标回退翻转.
      await queryClient.invalidateQueries({
        queryKey: getMetadataQueryKey({ path: { metadata_id: variables.path.metadata_id } }),
      });
    },
    onError: (err) => {
      queuedLocksRef.current = null;
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      });
    },
    onSettled: () => {
      const queued = queuedLocksRef.current;
      queuedLocksRef.current = null;
      if (queued) {
        // 条目已切换时按原条目补发.
        lockMutation.mutate({ path: { metadata_id: queued.id }, body: { fields: queued.fields } });
        return;
      }
      setPendingLock(null);
      setLockTarget(null);
    },
  });
  const serverLockedFields = useMemo(
    () => new Set<MetadataField>(data?.metadata.locked_fields ?? []),
    [data?.metadata.locked_fields],
  );
  // 乐观显示目标集合; 在途状态不扩散到其它锁控件.
  const lockedFields = useMemo(
    () =>
      lockTarget && lockTarget.id === id
        ? new Set<MetadataField>(lockTarget.fields)
        : serverLockedFields,
    [lockTarget, id, serverLockedFields],
  );

  async function handleAddTags(selection: { tagIds: number[]; createNames: string[] }) {
    const names = [
      ...new Set(
        selection.createNames.map((name) => name.trim()).filter((name) => name.length > 0),
      ),
    ];
    if (selection.tagIds.length === 0 && names.length === 0) return;
    try {
      // 新建与挂载各一次请求: 名称 → id 由批量创建端点取回, 已存在的名称直接复用
      let createdIds: number[] = [];
      let created = 0;
      if (names.length > 0) {
        const ensured = await ensureTagsMutation.mutateAsync({ body: { names } });
        createdIds = ensured.items.map((tag) => tag.id);
        created = ensured.created;
        // 标签此刻已落库; created 为 0 也可能是别人刚建的同名行落在候选之外, 故一律重取
        void queryClient.invalidateQueries({ queryKey: listFacetsQueryKey(USER_TAG_FACET_LIST) });
      }
      await applyTagsMutation.mutateAsync({
        body: { ids: [id], user_tag_ids: [...selection.tagIds, ...createdIds], action: "attach" },
      });
      notifications.show({
        message: created > 0 ? t("common:toast.userTagCreated") : t("common:toast.userTagAttached"),
        color: "blue",
      });
      invalidateDetail();
    } catch (err) {
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      });
    }
  }

  async function handleDetachTags(tagIds: number[]) {
    if (tagIds.length === 0) return;
    try {
      await applyTagsMutation.mutateAsync({
        body: { ids: [id], user_tag_ids: tagIds, action: "detach" },
      });
      notifications.show({ message: t("common:toast.userTagDetached"), color: "blue" });
      invalidateDetail();
    } catch (err) {
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      });
    }
  }

  useEffect(() => {
    const plotElement = plotTextRef.current;
    const originalPlotElement = originalPlotTextRef.current;

    const updateOverflow = () => {
      setPlotOverflow(
        Boolean(plotElement && plotElement.scrollHeight > plotElement.clientHeight + 1),
      );
      setOriginalPlotOverflow(
        Boolean(
          originalPlotElement &&
          originalPlotElement.scrollHeight > originalPlotElement.clientHeight + 1,
        ),
      );
    };

    updateOverflow();

    const observer = new ResizeObserver(updateOverflow);
    if (plotElement && data?.metadata.plot != null) observer.observe(plotElement);
    if (originalPlotElement && data?.metadata.original_plot != null) {
      observer.observe(originalPlotElement);
    }

    return () => observer.disconnect();
  }, [data?.metadata.plot, data?.metadata.original_plot]);

  if (!validId) {
    return (
      <Alert color="red" icon={<IconAlertCircle size={18} />}>
        {t("invalidId")}
      </Alert>
    );
  }

  if (isLoading) {
    return <Loader />;
  }

  if (isError || !data) {
    return (
      <Alert color="red" icon={<IconAlertCircle size={18} />}>
        {t("notFound")}
      </Alert>
    );
  }

  const item: MetadataResponse = data.metadata;
  // 详情只展示一张主图: 优先横版封面, 失败或不存在时回退竖版海报.
  const coverImageSrc = item.cover_url ?? item.cover_urls?.[0] ?? null;
  const posterSrc = item.poster_url ?? item.poster_urls?.[0] ?? null;
  const coverSrc =
    coverImageSrc && !coverBroken ? coverImageSrc : posterSrc && !posterBroken ? posterSrc : null;
  const coverSource = coverSrc ? item.image_sources?.[coverSrc] : undefined;
  const coverUrl = proxyImageUrl(coverSrc, coverSource);
  const coverFailed = Boolean((coverImageSrc || posterSrc) && !coverUrl);
  // 取成局部量, 供播放分支在回调里引用 (属性访问的收窄不进闭包).
  const trailerUrl = item.trailer_url ?? null;
  const hasExtrafanart = item.extrafanart && item.extrafanart.length > 0;
  const runtime = formatRuntime(item.runtime);
  const allLocked = LOCKABLE_FIELDS.filter(
    (field) => field !== "original_title" && field !== "original_plot",
  ).every((field) => pairedLockFields(field).some((candidate) => lockedFields.has(candidate)));

  function applyLocks(fields: readonly MetadataField[], pending: MetadataField | null = null) {
    const target = [...fields];
    setPendingLock(pending);
    setLockTarget({ id, fields: target });
    if (lockMutation.isPending) {
      queuedLocksRef.current = { id, fields: target };
      return;
    }
    lockMutation.mutate({ path: { metadata_id: id }, body: { fields: target } });
  }

  function toggleLock(field: MetadataField) {
    const pair = pairedLockFields(field);
    const next = new Set(lockedFields);
    // 只要一侧已锁, 点击共享开关就同时解锁两侧, 修复历史上可能存在的不一致状态.
    if (pair.some((candidate) => next.has(candidate))) {
      pair.forEach((candidate) => next.delete(candidate));
    } else {
      pair.forEach((candidate) => next.add(candidate));
    }
    applyLocks(
      LOCKABLE_FIELDS.filter((candidate) => next.has(candidate)),
      field,
    );
  }

  const lockProps = (field: MetadataField): LockProps<MetadataField> => {
    const pair = pairedLockFields(field);
    return {
      field,
      locked: pair.some((candidate) => lockedFields.has(candidate)),
      busy: pair.includes(pendingLock as MetadataField),
      onToggleLock: toggleLock,
    };
  };

  function handleCoverError() {
    if (coverSrc && coverSrc === coverImageSrc) {
      setCoverBroken(true);
      return;
    }
    if (coverSrc && coverSrc === posterSrc) {
      setPosterBroken(true);
    }
  }

  // 失败记录按地址判定, 因此重新打开同一个地址时必须清除, 否则会直接显示上次的提示.
  function openTrailer() {
    setFailedTrailerUrl(null);
    setPlayingTrailer(true);
  }

  const trailerPlayButton =
    trailerUrl != null ? (
      <ActionIcon
        variant="filled"
        color="dark"
        radius="xl"
        size={56}
        aria-label={t("detail.playTrailer")}
        onClick={openTrailer}
        style={{
          position: "absolute",
          top: "50%",
          left: "50%",
          transform: "translate(-50%, -50%)",
          opacity: 0.88,
          zIndex: 1,
        }}
      >
        <IconPlayerPlay size={28} />
      </ActionIcon>
    ) : null;

  return (
    // 下沿留出的空白比其余三边大得多: 滚到底时末尾的卡片不贴视口底边, 还能再滚一截.
    <Stack gap="md" pb="calc(var(--amane-vh) * 0.1)">
      <Group align="flex-start" wrap="wrap" gap={44} style={{ flexDirection: "row-reverse" }}>
        <Stack gap="xs" style={{ flex: "3 1 360px", minWidth: 280 }}>
          <div
            style={{
              position: "relative",
              width: "100%",
              borderRadius: "var(--mantine-radius-md)",
              overflow: "hidden",
              background: playingTrailer ? "#000" : "var(--mantine-color-default-hover)",
              // 无可展示封面时用 16:9 占位; 有封面则由 img 撑住尺寸, 播放不跳变.
              ...(!coverUrl ? { aspectRatio: "16 / 9" as const } : {}),
            }}
          >
            {coverUrl && (
              <ProxyImage
                key={coverUrl}
                src={coverUrl}
                alt={playingTrailer ? "" : item.number}
                referrerPolicy="no-referrer"
                aria-hidden={playingTrailer}
                onError={handleCoverError}
                style={{
                  width: "100%",
                  height: "auto",
                  display: "block",
                  // 播放时保留原图占位, 避免切换到 video 后比例跳变.
                  visibility: playingTrailer ? "hidden" : "visible",
                }}
                placeholder={<div style={{ aspectRatio: "16 / 9" }} aria-hidden />}
              />
            )}
            {!playingTrailer && (
              <>
                <FilePhaseOverlay phase={item.file_phase} />
                {(item.vr || item.score != null) && (
                  <Group
                    pos="absolute"
                    top={6}
                    right={6}
                    gap={4}
                    wrap="nowrap"
                    align="flex-end"
                    style={{ flexDirection: "column" }}
                  >
                    {item.vr && <VrOverlayChip />}
                    {item.score != null && (
                      <OverlayChip>
                        <IconStar
                          size={11}
                          color="var(--mantine-color-yellow-4)"
                          fill="var(--mantine-color-yellow-4)"
                        />
                        <OverlayChipLabel>{item.score.toFixed(2)}</OverlayChipLabel>
                      </OverlayChip>
                    )}
                  </Group>
                )}
                {formatReleaseYearMonth(item.release) && (
                  <Box pos="absolute" bottom={6} right={6}>
                    <OverlayChip>
                      <IconCalendar size={12} color="var(--mantine-color-cyan-3)" />
                      <OverlayChipLabel ff="monospace" lts={0.3}>
                        {formatReleaseYearMonth(item.release)}
                      </OverlayChipLabel>
                    </OverlayChip>
                  </Box>
                )}
              </>
            )}

            {playingTrailer && trailerUrl != null ? (
              <>
                {/* 绝对定位铺满封面所在的盒子: 盒子的高度由封面撑住, 播放器不能改写它.
                    失败提示与点播面板同形: 播放器不渲染, 黑底给出说明. */}
                <div style={{ position: "absolute", inset: 0, background: "#000" }}>
                  {failedTrailerUrl === trailerUrl ? (
                    <div
                      style={{
                        height: "100%",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        padding: 16,
                      }}
                    >
                      <Alert color="red" variant="light" maw={520}>
                        <Text size="sm">{t("detail.trailerFailed")}</Text>
                      </Alert>
                    </div>
                  ) : (
                    <Suspense fallback={<Skeleton height="100%" />}>
                      <LazyPlaybackPlayer
                        key={trailerUrl}
                        href={trailerUrl}
                        kind={trailerKind(trailerUrl)}
                        seekable
                        autoPlay
                        onFailed={() => setFailedTrailerUrl(trailerUrl)}
                      />
                    </Suspense>
                  )}
                </div>
                <ActionIcon
                  variant="filled"
                  color="dark"
                  radius="xl"
                  size="sm"
                  aria-label={t("detail.closeTrailer")}
                  onClick={() => setPlayingTrailer(false)}
                  style={{ position: "absolute", top: 8, right: 8, zIndex: 1 }}
                >
                  <IconX size={14} />
                </ActionIcon>
              </>
            ) : coverUrl ? (
              <>
                <button
                  type="button"
                  onClick={coverLightbox.open}
                  aria-label={item.number}
                  style={{
                    position: "absolute",
                    inset: 0,
                    padding: 0,
                    border: "none",
                    background: "none",
                    cursor: "zoom-in",
                  }}
                />
                {trailerPlayButton}
              </>
            ) : (
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 10,
                  padding: 16,
                }}
              >
                <IconPhotoOff
                  size={36}
                  stroke={1.25}
                  color="var(--mantine-color-dimmed)"
                  aria-hidden
                />
                <Text size="sm" ff="monospace" c="dimmed" ta="center">
                  {item.number}
                </Text>
                {coverFailed && (
                  <Text size="xs" c="dimmed" ta="center">
                    {t("detail.coverUnavailable")}
                  </Text>
                )}
                {trailerUrl != null && (
                  <ActionIcon
                    variant="filled"
                    color="dark"
                    radius="xl"
                    size={48}
                    aria-label={t("detail.playTrailer")}
                    onClick={openTrailer}
                    style={{ opacity: 0.88 }}
                  >
                    <IconPlayerPlay size={24} />
                  </ActionIcon>
                )}
              </div>
            )}
          </div>
          <Group gap="xs" wrap="wrap">
            <input
              ref={coverUploadRef}
              type="file"
              accept="image/jpeg,image/png,image/webp,image/gif,image/avif"
              hidden
              onChange={(event) => void handleImageUpload("cover", event.currentTarget.files?.[0])}
            />
            <input
              ref={posterUploadRef}
              type="file"
              accept="image/jpeg,image/png,image/webp,image/gif,image/avif"
              hidden
              onChange={(event) => void handleImageUpload("poster", event.currentTarget.files?.[0])}
            />
            <Tooltip label={t("detail.cropPoster.noCover")} disabled={coverImageSrc != null}>
              <Box display="inline-block">
                <Button
                  size="xs"
                  variant="light"
                  leftSection={<IconCrop size={14} />}
                  disabled={!coverImageSrc}
                  onClick={() => setCropOpen(true)}
                >
                  {t("detail.cropPoster.action")}
                </Button>
              </Box>
            </Tooltip>
            <Button
              size="xs"
              variant="light"
              leftSection={<IconPhoto size={14} />}
              loading={uploadingImage === "cover"}
              disabled={uploadingImage !== null}
              onClick={() => coverUploadRef.current?.click()}
            >
              {t("detail.uploadCover")}
            </Button>
            <Button
              size="xs"
              variant="light"
              leftSection={<IconPhoto size={14} />}
              loading={uploadingImage === "poster"}
              disabled={uploadingImage !== null}
              onClick={() => posterUploadRef.current?.click()}
            >
              {t("detail.uploadPoster")}
            </Button>
            <LockChip label={t("detail.fields.cover")} {...lockProps("cover_urls")} />
            <LockChip label={t("detail.fields.poster")} {...lockProps("poster_urls")} />
            <LockChip label={t("detail.fields.trailer")} {...lockProps("trailer_urls")} />
            {metadataNavigation && currentMetadataIndex >= 0 ? (
              <Group
                gap="xs"
                align="center"
                wrap="nowrap"
                style={{ marginLeft: "auto", flexShrink: 0 }}
              >
                <Button
                  size="xs"
                  variant="default"
                  leftSection={<IconChevronLeft size={14} />}
                  disabled={editOpen || currentMetadataIndex === 0}
                  onClick={() => navigateToMetadataIndex(currentMetadataIndex - 1)}
                >
                  上一部
                </Button>
                <Text size="xs" c="dimmed" ff="monospace" style={{ whiteSpace: "nowrap" }}>
                  {currentMetadataIndex + 1} / {metadataNavigation.total}
                </Text>
                <Button
                  size="xs"
                  variant="default"
                  rightSection={<IconChevronRight size={14} />}
                  disabled={editOpen || currentMetadataIndex >= metadataNavigation.ids.length - 1}
                  onClick={() => navigateToMetadataIndex(currentMetadataIndex + 1)}
                >
                  下一部
                </Button>
              </Group>
            ) : !metadataNavigation && !metadataNavigationError ? (
              <Group gap="xs" align="center" style={{ marginLeft: "auto" }}>
                <Loader size="xs" />
                <Text size="xs" c="dimmed">
                  正在加载片库导航列表…
                </Text>
              </Group>
            ) : metadataNavigationError ? (
              <Group gap="xs" align="center" style={{ marginLeft: "auto" }}>
                <Text size="xs" c="red">
                  片库导航列表加载失败
                </Text>
                <Button size="xs" variant="subtle" onClick={() => void refetchMetadataNavigation()}>
                  重试
                </Button>
              </Group>
            ) : metadataNavigation && currentMetadataIndex < 0 ? (
              <Text size="xs" c="dimmed" style={{ marginLeft: "auto" }}>
                当前影片不在此筛选结果中，无法切换。
              </Text>
            ) : null}
          </Group>
        </Stack>

        <Stack gap="sm" style={{ flex: "2 1 280px", minWidth: 260 }}>
          <div>
            <Title order={2} ff="monospace">
              {item.number}
            </Title>
            {(item.title || item.original_title) && (
              <Stack gap={2}>
                {item.title && (
                  <Group
                    gap={2}
                    align="center"
                    wrap="nowrap"
                    style={{
                      width: "min(calc(100% + 44px), calc(100vw - 32px))",
                      minWidth: 0,
                    }}
                  >
                    <Box style={{ flex: "0 1 auto", minWidth: 0 }}>
                      <Tooltip label={item.title}>
                        <Text
                          c="dimmed"
                          style={{
                            display: "block",
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {item.title}
                        </Text>
                      </Tooltip>
                    </Box>
                    <Box style={{ flexShrink: 0 }}>
                      <LockToggle {...lockProps("title")} />
                    </Box>
                    {item.original_title &&
                      manualTranslateAction("title", t("detail.manualTranslateTitle"))}
                  </Group>
                )}
                {item.original_title && (
                  <Group
                    gap={2}
                    align="center"
                    wrap="nowrap"
                    style={{
                      width: "min(calc(100% + 44px), calc(100vw - 32px))",
                      minWidth: 0,
                    }}
                  >
                    <Text size="sm" c="dimmed" style={{ flexShrink: 0 }}>
                      {t("detail.fields.originalTitle")}:
                    </Text>
                    <Box style={{ flex: "0 1 auto", minWidth: 0 }}>
                      <Tooltip label={item.original_title}>
                        <Text
                          size="sm"
                          c="dimmed"
                          style={{
                            display: "block",
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {item.original_title}
                        </Text>
                      </Tooltip>
                    </Box>
                    {!item.title && (
                      <Box style={{ flexShrink: 0 }}>
                        <LockToggle {...lockProps("title")} />
                      </Box>
                    )}
                    {!item.title &&
                      item.original_title &&
                      manualTranslateAction("title", t("detail.manualTranslateTitle"))}
                  </Group>
                )}
              </Stack>
            )}
          </div>

          <Group gap="lg" wrap="wrap" align="flex-start">
            {item.studio && (
              <FieldBlock label={t("detail.fields.studio")} lock={lockProps("studio")} alignValue>
                <FacetBadge kind="studio" id={data.studio_id} name={item.studio} />
              </FieldBlock>
            )}
            {item.publisher && (
              <FieldBlock
                label={t("detail.fields.publisher")}
                lock={lockProps("publisher")}
                alignValue
              >
                <FacetBadge kind="publisher" id={data.publisher_id} name={item.publisher} />
              </FieldBlock>
            )}
            {(item.series_names?.length || item.series) && (
              <FieldBlock label={t("detail.fields.series")} lock={lockProps("series")} alignValue>
                <Group gap={6} wrap="wrap">
                  {(item.series_names?.length
                    ? item.series_names
                    : item.series
                      ? [item.series]
                      : []
                  ).map((name) => (
                    <FacetBadge
                      key={name}
                      kind="series"
                      id={data.series_ids?.[name] ?? (name === item.series ? data.series_id : null)}
                      name={name}
                    />
                  ))}
                </Group>
              </FieldBlock>
            )}
            {item.release && (
              <FieldBlock label={t("detail.fields.release")} lock={lockProps("release")} alignValue>
                <Badge color="indigo" variant="light" size="sm" tt="none">
                  {item.release}
                </Badge>
              </FieldBlock>
            )}
            {runtime && (
              <FieldBlock label={t("detail.fields.runtime")} lock={lockProps("runtime")} alignValue>
                <Badge color="teal" variant="light" size="sm" tt="none">
                  {runtime}
                </Badge>
              </FieldBlock>
            )}
            {item.score != null && (
              <FieldBlock label={t("detail.fields.score")} lock={lockProps("score")}>
                <Badge color="yellow" variant="light" leftSection={<IconStar size={12} />}>
                  {item.score.toFixed(2)}
                </Badge>
              </FieldBlock>
            )}
            {item.vr && (
              <FieldBlock label={t("detail.fields.vr")}>
                <VrBadge />
              </FieldBlock>
            )}
          </Group>

          {item.directors && item.directors.length > 0 && (
            <FieldBlock label={t("detail.fields.directors")} lock={lockProps("directors")}>
              <Group gap={6}>
                {item.directors.map((d) => (
                  <FacetBadge key={d} kind="director" id={data.director_ids?.[d]} name={d} />
                ))}
              </Group>
            </FieldBlock>
          )}

          {item.actors && item.actors.length > 0 && (
            <FieldBlock label={t("detail.fields.actors")} lock={lockProps("actors")}>
              <Group gap={6}>
                {item.actors.map((a) => (
                  <FacetBadge
                    key={a}
                    kind="actor"
                    id={data.actor_ids?.[a]}
                    name={a}
                    gender={data.actor_genders?.[a]}
                  />
                ))}
              </Group>
            </FieldBlock>
          )}

          {item.tags && item.tags.length > 0 && (
            <FieldBlock label={t("detail.fields.tags")} lock={lockProps("tags")}>
              <Group gap={6}>
                {item.tags.map((tg) => (
                  <FacetBadge key={tg} kind="tag" id={data.tag_ids?.[tg]} name={tg} />
                ))}
              </Group>
            </FieldBlock>
          )}

          <FieldBlock label={t("detail.userTags")}>
            <Group gap={6} align="center" wrap="wrap">
              {(data.user_tags ?? []).map((tag) => (
                <FacetBadge key={tag.id} kind="user_tag" id={tag.id} name={tag.name} />
              ))}
              <UserTagActions
                attached={data.user_tags ?? []}
                candidates={(userTagOptions?.items ?? []).filter(
                  (tag) => !(data.user_tags ?? []).some((attached) => attached.id === tag.id),
                )}
                onChoose={(selection) => void handleAddTags(selection)}
                onDetach={(ids) => void handleDetachTags(ids)}
                disabled={ensureTagsMutation.isPending || applyTagsMutation.isPending}
              />
            </Group>
          </FieldBlock>

          {item.source_urls && Object.keys(item.source_urls).length > 0 && (
            <FieldBlock label={t("detail.fields.sourceUrls")}>
              <Group gap={6}>
                {Object.entries(item.source_urls).flatMap(([site, raw]) => {
                  if (typeof raw !== "string" || !/^https?:\/\//i.test(raw)) return [];
                  return [
                    <Badge
                      key={site}
                      component="a"
                      href={raw}
                      target="_blank"
                      rel="noreferrer"
                      variant="outline"
                      color="gray"
                      size="sm"
                      rightSection={<IconExternalLink size={12} />}
                      style={{
                        cursor: "pointer",
                        textTransform: "none",
                        textDecoration: "none",
                      }}
                    >
                      {displaySourceName(site)}
                    </Badge>,
                  ];
                })}
              </Group>
            </FieldBlock>
          )}

          {(item.plot || item.original_plot) && (
            <Stack gap="sm">
              {item.plot && (
                <FieldBlock
                  label={t("detail.fields.plot")}
                  lock={lockProps("plot")}
                  action={
                    item.original_plot
                      ? manualTranslateAction("plot", t("detail.manualTranslatePlot"))
                      : undefined
                  }
                >
                  <Text
                    ref={plotTextRef}
                    size="sm"
                    lineClamp={8}
                    style={{ whiteSpace: "pre-line" }}
                  >
                    {item.plot}
                  </Text>
                  {plotOverflow && (
                    <Button variant="subtle" size="xs" px={0} onClick={() => setPlotDialog("plot")}>
                      {t("view.more")}
                    </Button>
                  )}
                </FieldBlock>
              )}
              {item.original_plot && (
                <FieldBlock
                  label={t("detail.fields.originalPlot")}
                  lock={!item.plot ? lockProps("plot") : undefined}
                  action={
                    !item.plot && item.original_plot
                      ? manualTranslateAction("plot", t("detail.manualTranslatePlot"))
                      : undefined
                  }
                >
                  <Text
                    ref={originalPlotTextRef}
                    size="sm"
                    lineClamp={8}
                    style={{ whiteSpace: "pre-line" }}
                  >
                    {item.original_plot}
                  </Text>
                  {originalPlotOverflow && (
                    <Button
                      variant="subtle"
                      size="xs"
                      px={0}
                      onClick={() => setPlotDialog("original_plot")}
                    >
                      {t("view.more")}
                    </Button>
                  )}
                </FieldBlock>
              )}
            </Stack>
          )}

          {hasExtrafanart && (
            <FieldBlock
              label={`${t("detail.fields.extrafanart")} (${item.extrafanart?.length})`}
              lock={lockProps("extrafanart")}
            >
              <FanartStrip
                images={item.extrafanart ?? []}
                maxVisible={12}
                expandInModal
                imageSources={item.image_sources ?? {}}
              />
            </FieldBlock>
          )}

          <Group gap="xs" pt="xs">
            <Menu shadow="md" position="bottom-start">
              <Menu.Target>
                <Button
                  size="xs"
                  variant="light"
                  leftSection={<IconRefresh size={14} />}
                  loading={scrapeMutation.isPending}
                >
                  {t("actions.scrape")}
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Item
                  disabled={item.content_type === "western"}
                  onClick={() =>
                    scrapeMutation.mutate({
                      body: {
                        type: "scrape",
                        number: item.number,
                        metadata_id: item.id,
                        content_type: item.content_type,
                      },
                    })
                  }
                >
                  <Text size="sm">{t("common:actions.scrapeNormal")}</Text>
                  <Text size="xs" c="dimmed">
                    {t("common:actions.scrapeNormalDesc")}
                  </Text>
                </Menu.Item>
                <Menu.Item
                  disabled={item.content_type === "western" && !item.theporndb_uuid}
                  onClick={() =>
                    scrapeMutation.mutate({
                      body: {
                        type: "scrape",
                        number: item.number,
                        metadata_id: item.id,
                        content_type: item.content_type,
                        ...(item.content_type === "western"
                          ? { theporndb_uuid: item.theporndb_uuid ?? undefined }
                          : {}),
                        use_cache: [],
                      },
                    })
                  }
                >
                  <Text size="sm">{t("common:actions.scrapeForce")}</Text>
                  <Text size="xs" c="dimmed">
                    {t("common:actions.scrapeForceDesc")}
                  </Text>
                </Menu.Item>
              </Menu.Dropdown>
            </Menu>
            <Button
              size="xs"
              variant="light"
              leftSection={<IconPencil size={14} />}
              onClick={() => setEditOpen(true)}
            >
              {t("common:actions.edit")}
            </Button>
            <Menu shadow="md" position="bottom-start">
              <Menu.Target>
                <Button
                  size="xs"
                  variant="light"
                  color={allLocked ? "yellow" : "gray"}
                  leftSection={<IconLock size={14} />}
                  loading={lockMutation.isPending}
                >
                  {t("lock.manage")}
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Item onClick={() => applyLocks(allLocked ? [] : LOCKABLE_FIELDS)}>
                  {allLocked ? t("lock.clearAll") : t("lock.all")}
                </Menu.Item>
                <Menu.Divider />
                {LOCKABLE_FIELDS.filter(
                  (field) => field !== "original_title" && field !== "original_plot",
                ).map((field) => {
                  const pair = pairedLockFields(field);
                  const isLocked = pair.some((candidate) => lockedFields.has(candidate));
                  const label =
                    pair.length === 2
                      ? `${t(FIELD_LABEL_KEY[pair[0]])} / ${t(FIELD_LABEL_KEY[pair[1]])}`
                      : t(FIELD_LABEL_KEY[field]);
                  return (
                    <Menu.Item
                      key={field}
                      onClick={() => toggleLock(field)}
                      leftSection={isLocked ? <IconLock size={14} /> : <IconLockOpen size={14} />}
                      rightSection={isLocked ? <IconCheck size={14} /> : undefined}
                    >
                      {label}
                    </Menu.Item>
                  );
                })}
              </Menu.Dropdown>
            </Menu>
            <Button
              size="xs"
              variant="light"
              color="grape"
              leftSection={<IconGitMerge size={14} />}
              onClick={() => setMergeOpen(true)}
            >
              {t("merge.title")}
            </Button>
            <Button
              size="xs"
              variant="light"
              color="red"
              leftSection={<IconTrash size={14} />}
              loading={deleteMutation.isPending}
              onClick={() => void handleDelete()}
            >
              {t("common:actions.delete")}
            </Button>
          </Group>
        </Stack>
      </Group>

      <PlaybackPanel
        metadataId={id}
        seekRequest={seekRequest}
        onSeekHandled={() => setSeekRequest(null)}
        onCanSeekChange={setCanSeek}
      />

      {/* 宽屏下并排, 窄屏落回上下叠放; 各自保持自然高度, 拉平会把空白挪进较短的一栏. */}
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md" style={{ alignItems: "start" }}>
        <Card withBorder radius="md" p="md">
          <Title order={5} mb="sm">
            {t("detail.connections")}
          </Title>
          {data.files.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t("detail.noFiles")}
            </Text>
          ) : (
            <Stack gap={6}>
              {data.files.map((f) => (
                <Group key={f.id} justify="space-between" gap="xs" wrap="nowrap">
                  <Stack gap={4} style={{ minWidth: 0, flex: 1 }}>
                    <Text size="sm" truncate="end" ff="monospace">
                      {f.path}
                    </Text>
                    <FilePhaseBadges phase={f} />
                  </Stack>
                  <Badge size="sm" variant="light">
                    {f.status}
                  </Badge>
                  {/* 逐文件的删除只在媒体库详情页做: 这里只把人送过去, 并按该文件的路径过滤列表. */}
                  <ActionIcon
                    variant="subtle"
                    size="sm"
                    aria-label={t("detail.openInLibrary")}
                    onClick={() =>
                      void navigate({
                        to: "/libraries/$libraryId",
                        params: { libraryId: String(f.library_id) },
                        search: { q: f.path },
                      })
                    }
                  >
                    <IconFolders size={16} />
                  </ActionIcon>
                </Group>
              ))}
            </Stack>
          )}
        </Card>

        <Stack gap="sm" style={{ minWidth: 0 }}>
          <CommentSection
            metadataId={id}
            comments={data.comments ?? []}
            canSeek={canSeek}
            onSeek={requestSeek}
          />
        </Stack>
      </SimpleGrid>

      <Modal
        opened={editOpen}
        onClose={() => setEditOpen(false)}
        title={`${t("edit.title")} — ${item.number}`}
        size="72rem"
        styles={{ body: { paddingBottom: 88 } }}
      >
        {editSchema ? (
          <SchemaForm
            schema={editSchema}
            prefix="editor"
            i18nPrefix="metadata"
            fieldLayout="grid"
            actionsPlacement="affix"
            values={(() => {
              const bag: Record<string, unknown> = { ...item };
              const out: Record<string, unknown> = {};
              // WESTERN 编辑界面把专用 UUID 列映射为 external_ids.theporndb 行显示；
              // 保存时仓储层再将该行写回 theporndb_uuid, 不改变其他分类的编辑行为.
              const westernExternalIds = isRecord(bag.external_ids) ? { ...bag.external_ids } : {};
              if (item.content_type === "western") {
                westernExternalIds.theporndb = item.theporndb_uuid ?? "";
              }
              for (const key of Object.keys(editSchema.properties ?? {})) {
                out[key] =
                  key === "external_ids" && item.content_type === "western"
                    ? westernExternalIds
                    : (bag[key] ?? null);
              }
              return out;
            })()}
            fieldRenderers={metadataFieldRenderers}
            onSave={(patch) => updateMutation.mutate({ path: { metadata_id: id }, body: patch })}
            saving={updateMutation.isPending}
          />
        ) : (
          <Text size="sm" c="dimmed">
            {t("common:status.loading")}
          </Text>
        )}
      </Modal>

      <Modal
        opened={plotDialog !== null}
        onClose={() => setPlotDialog(null)}
        title={plotDialog === "plot" ? t("detail.fields.plot") : t("detail.fields.originalPlot")}
        size="40rem"
        centered
        styles={{
          body: {
            maxHeight: "70vh",
            overflowY: "auto",
          },
        }}
      >
        <Text size="sm" style={{ whiteSpace: "pre-line", userSelect: "text" }}>
          {plotDialog === "plot" ? item.plot : item.original_plot}
        </Text>
      </Modal>

      <MergeDialog
        metadata={item}
        opened={mergeOpen}
        onClose={() => setMergeOpen(false)}
        onMerged={invalidateDetail}
      />

      {coverImageSrc && (
        <PosterCropDialog
          opened={cropOpen}
          onClose={() => setCropOpen(false)}
          metadataId={id}
          coverUrl={coverImageSrc}
          contentType={item.content_type}
          onSuccess={() => {
            invalidateDetail();
            void queryClient.invalidateQueries({ queryKey: listMetadataQueryKey() });
          }}
        />
      )}

      {coverLightboxOpen && coverSrc && (
        <FanartLightbox
          images={[coverSrc]}
          onClose={coverLightbox.close}
          imageSources={item.image_sources ?? {}}
        />
      )}
    </Stack>
  );
}

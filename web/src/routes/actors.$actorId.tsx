import {
  ActionIcon,
  Anchor,
  Badge,
  Box,
  Breadcrumbs,
  Button,
  Divider,
  Group,
  Loader,
  Menu,
  rem,
  Stack,
  Text,
  Select,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import {
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconCrop,
  IconEraser,
  IconExternalLink,
  IconFilter,
  IconLock,
  IconLockOpen,
  IconLanguage,
  IconPencil,
  IconPhoto,
  IconRefresh,
  IconStar,
  IconTrash,
} from "@tabler/icons-react";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  batchClearActorPersonMutation,
  batchSubmitTasksMutation,
  deleteFacetMutation,
  getActorOptions,
  getActorQueryKey,
  listActorsQueryKey,
  listMetadataInfiniteOptions,
  listMetadataQueryKey,
  renameFacetMutation,
  setActorLocksMutation,
  updateActorMutation,
} from "@/client/@tanstack/react-query.gen";
import { listActors } from "@/client/sdk.gen";
import type { ActorField, ActorResponse, CacheKind } from "@/client/types.gen";
import { InfiniteScrollSentinel } from "@/components/common/infinite-scroll-sentinel";
import { SortMenu } from "@/components/common/sort-menu";
import { ActorAvatarCropDialog } from "@/components/media/actor-avatar-crop-dialog";
import { ActorEditDialog } from "@/components/media/actor-edit-dialog";
import { ActorUserTags } from "@/components/media/actor-user-tags";
import { ClearPersonNotice } from "@/components/media/clear-person-notice";
import { FanartLightbox } from "@/components/media/fanart-lightbox";
import { LockChip, LockToggle, type LockProps } from "@/components/media/field-lock";
import { PosterGrid } from "@/components/media/poster-grid";
import { ACTOR_FIELD_LABEL_KEY, LOCKABLE_ACTOR_FIELDS } from "@/lib/actors/fields";
import { actorListQueryFromSearch, actorsBrowseSearchSchema } from "@/lib/actors/browse";
import { extractErrorMessage } from "@/lib/api-error";
import { confirm } from "@/lib/confirm";
import { metaSearchForFacet } from "@/lib/facets";
import { ageFromBirthday } from "@/lib/format-birthday";
import { nextOffsetPageParam } from "@/lib/infinite-list";
import { DEFAULT_METADATA_SORT_PREFERENCE, METADATA_SORT_OPTIONS } from "@/lib/media/browse";
import { apiFetch } from "@/lib/api-token";
import { proxyImageUrl } from "@/lib/utils";
import { ProxyImage } from "@/components/media/proxy-image";
import { type UncollectedBuildModule, useUIStore } from "@/stores/ui";

const CHUNK = 30;
const AVATAR_WIDTH = 240;

/** 无图占位高度: 主图排队占位与无照片占位共用. */
const NO_PHOTO_HEIGHT = 320;

/** 主图加载失败时的占位 (对齐原 Mantine Image fallbackSrc 行为). */
const FALLBACK_IMAGE_SRC = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'/%3E";

export const Route = createFileRoute("/actors/$actorId")({
  validateSearch: actorsBrowseSearchSchema,
  component: ActorDetailPage,
});

function FieldBlock({
  label,
  children,
  lock,
  action,
}: {
  label: string;
  children: ReactNode;
  lock?: LockProps<ActorField>;
  action?: ReactNode;
}) {
  return (
    <div>
      <Group gap={4} wrap="nowrap" align="center" mb={4}>
        <Text size="xs" c="dimmed">
          {label}
        </Text>
        {lock && <LockToggle {...lock} />}
        {action}
      </Group>
      <div>{children}</div>
    </div>
  );
}

function EmptyValue() {
  return (
    <Text size="sm" c="dimmed">
      —
    </Text>
  );
}

function ActorDetailPage() {
  const { actorId } = Route.useParams();
  const browseSearch = Route.useSearch();
  const { t } = useTranslation(["metadata", "common"]);
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const id = Number(actorId);
  const validId = Number.isInteger(id) && id > 0;

  const [editOpen, setEditOpen] = useState(false);
  const [cropOpen, setCropOpen] = useState(false);
  const [translatingOverview, setTranslatingOverview] = useState(false);
  const actorBrowseQuery = useMemo(() => actorListQueryFromSearch(browseSearch), [browseSearch]);
  const { data: actorNavigation } = useQuery({
    queryKey: ["actor-navigation", actorBrowseQuery],
    queryFn: async () => {
      const ids: number[] = [];
      let offset = 0;
      let total = 0;
      do {
        const { data: page } = await listActors({
          query: { ...actorBrowseQuery, offset, limit: 1000 },
          throwOnError: true,
        });
        total = page.total;
        if (page.items.length === 0) break;
        ids.push(...page.items.map((item) => item.id));
        offset = ids.length;
      } while (offset < total);
      return { ids, total };
    },
    enabled: validId,
  });
  const currentActorIndex = actorNavigation?.ids.indexOf(id) ?? -1;
  // Warm adjacent detail queries while the current actor is visible. Navigating then
  // reuses cached data instead of briefly rendering the detail loading state.
  useEffect(() => {
    if (!actorNavigation || currentActorIndex < 0) return;
    const adjacentIds = [
      actorNavigation.ids[currentActorIndex - 1],
      actorNavigation.ids[currentActorIndex + 1],
    ].filter((candidateId): candidateId is number => candidateId != null);
    for (const adjacentActorId of adjacentIds) {
      void queryClient.prefetchQuery({
        ...getActorOptions({ path: { actor_id: adjacentActorId } }),
        staleTime: 30_000,
      });
    }
  }, [actorNavigation, currentActorIndex, queryClient]);
  // 未保存草稿只存在于编辑弹窗内; 弹窗关闭时表单按 formKey 重置, 不再用可能滞后的 dirty 状态锁导航.
  const navigateToActorIndex = useCallback(
    (index: number) => {
      if (editOpen) return;
      const targetId = actorNavigation?.ids[index];
      if (targetId == null) return;
      void navigate({
        to: "/actors/$actorId",
        params: { actorId: String(targetId) },
        search: browseSearch,
      });
    },
    [actorNavigation, browseSearch, editOpen, navigate],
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
      const nextIndex = currentActorIndex + (event.key === "ArrowLeft" ? -1 : 1);
      if (nextIndex < 0 || nextIndex >= (actorNavigation?.ids.length ?? 0)) return;
      event.preventDefault();
      navigateToActorIndex(nextIndex);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [actorNavigation, currentActorIndex, editOpen, navigateToActorIndex]);
  const actorWorksSort = useUIStore((state) => state.actorWorksSort);
  const setActorWorksSort = useUIStore((state) => state.setActorWorksSort);
  const actorWorksImageMode = useUIStore((state) => state.actorWorksImageMode);
  const setActorWorksImageMode = useUIStore((state) => state.setActorWorksImageMode);

  const { data: actor, isLoading: actorLoading } = useQuery({
    ...getActorOptions({ path: { actor_id: id } }),
    enabled: validId,
  });

  const { data, isLoading, hasNextPage, isFetchingNextPage, fetchNextPage } = useInfiniteQuery({
    ...listMetadataInfiniteOptions({
      query: {
        limit: CHUNK,
        actor_id: [id],
        sort_by: actorWorksSort.sort_by,
        order: actorWorksSort.order,
      },
    }),
    enabled: validId,
    initialPageParam: 0,
    getNextPageParam: nextOffsetPageParam,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({
      queryKey: getActorQueryKey({ path: { actor_id: id } }),
    });
    void queryClient.invalidateQueries({ queryKey: listActorsQueryKey() });
    void queryClient.invalidateQueries({ queryKey: ["uncollected-scenes"] });
  };

  async function handleManualTranslateOverview() {
    if (translatingOverview) return;
    setTranslatingOverview(true);
    try {
      const response = await apiFetch(`/api/actors/${id}/translate`, {
        method: "POST",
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
      invalidate();
    } catch (err) {
      notifications.show({
        message: err instanceof Error ? err.message : t("common:toast.operationFailed"),
        color: "red",
      });
    } finally {
      setTranslatingOverview(false);
    }
  }

  const scrapeMutation = useMutation({
    ...batchSubmitTasksMutation(),
    onSuccess: (res) => {
      if (res.submitted > 0) {
        notifications.show({ message: t("browse.scrapeQueued"), color: "blue" });
        invalidate();
        return;
      }
      notifications.show({ message: t("common:toast.operationFailed"), color: "red" });
    },
    onError: (err) =>
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      }),
  });

  const updateMutation = useMutation({
    ...updateActorMutation(),
    onSuccess: () => {
      notifications.show({ message: t("common:toast.metadataUpdated"), color: "blue" });
      setEditOpen(false);

      invalidate();
    },
    onError: (err) =>
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      }),
  });

  const renameMutation = useMutation({
    ...renameFacetMutation(),
    onSuccess: () => {
      notifications.show({ message: t("actors.setDisplayNameDone"), color: "blue" });
      invalidate();
      // 展示名改写会同步影片真值, 刷新片库列表中的演员名
      void queryClient.invalidateQueries({ queryKey: listMetadataQueryKey() });
    },
    onError: (err) =>
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      }),
  });

  const clearMutation = useMutation({
    ...batchClearActorPersonMutation(),
    onSuccess: (res) => {
      if (res.cleared > 0) {
        notifications.show({ message: t("actors.clearPersonDone"), color: "blue" });
        invalidate();
        return;
      }
      notifications.show({ message: t("common:toast.operationFailed"), color: "red" });
    },
    onError: (err) =>
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      }),
  });

  const deleteMutation = useMutation({
    ...deleteFacetMutation(),
    onSuccess: () => {
      notifications.show({ message: t("common:toast.facetDeleted"), color: "blue" });
      void navigate({ to: "/actors", search: browseSearch });
    },
    onError: (err) =>
      notifications.show({
        message: extractErrorMessage(err, t("common:toast.operationFailed")),
        color: "red",
      }),
  });

  const [pendingLock, setPendingLock] = useState<ActorField | null>(null);
  const [lockTarget, setLockTarget] = useState<{ id: number; fields: ActorField[] } | null>(null);
  // 锁写入串行化: 在途点击合并为最后目标, 结算后补发.
  const queuedLocksRef = useRef<{ id: number; fields: ActorField[] } | null>(null);
  const lockMutation = useMutation({
    ...setActorLocksMutation(),
    onSuccess: async (_data, variables) => {
      // 失效按本次请求的条目; 等重取完成再撤销乐观显示, 避免图标回退翻转.
      await queryClient.invalidateQueries({
        queryKey: getActorQueryKey({ path: { actor_id: variables.path.actor_id } }),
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
        lockMutation.mutate({ path: { actor_id: queued.id }, body: { fields: queued.fields } });
        return;
      }
      setPendingLock(null);
      setLockTarget(null);
    },
  });
  const serverLockedFields = useMemo(
    () => new Set<ActorField>(actor?.locked_fields ?? []),
    [actor?.locked_fields],
  );
  // 乐观显示目标集合; 在途状态不扩散到其它锁控件.
  const lockedFields = useMemo(
    () =>
      lockTarget && lockTarget.id === id
        ? new Set<ActorField>(lockTarget.fields)
        : serverLockedFields,
    [lockTarget, id, serverLockedFields],
  );
  const allLocked = LOCKABLE_ACTOR_FIELDS.every((field) => lockedFields.has(field));

  function applyLocks(fields: readonly ActorField[], pending: ActorField | null = null) {
    const target = [...fields];
    setPendingLock(pending);
    setLockTarget({ id, fields: target });
    if (lockMutation.isPending) {
      queuedLocksRef.current = { id, fields: target };
      return;
    }
    lockMutation.mutate({ path: { actor_id: id }, body: { fields: target } });
  }

  function toggleLock(field: ActorField) {
    const next = new Set(lockedFields);
    if (next.has(field)) {
      next.delete(field);
    } else {
      next.add(field);
    }
    applyLocks(
      LOCKABLE_ACTOR_FIELDS.filter((candidate) => next.has(candidate)),
      field,
    );
  }

  const lockProps = (field: ActorField): LockProps<ActorField> => ({
    field,
    locked: lockedFields.has(field),
    busy: pendingLock === field,
    onToggleLock: toggleLock,
  });

  async function handleClear() {
    const ok = await confirm({
      title: t("actors.clearPerson"),
      message: (
        <ClearPersonNotice first={t("actors.clearPersonFields", { name: actor?.name ?? "" })} />
      ),
      confirmLabel: t("actors.clearPerson"),
    });
    if (!ok) return;
    clearMutation.mutate({ body: { ids: [id] } });
  }

  async function handleSetDisplay(alias: string) {
    const ok = await confirm({
      title: t("actors.setDisplayName"),
      message: t("actors.setDisplayNameBody", { name: actor?.name ?? "", alias }),
      confirmLabel: t("actors.setDisplayName"),
    });
    if (!ok) return;
    renameMutation.mutate({ path: { kind: "actor", facet_id: id }, body: { name: alias } });
  }

  async function handleDelete() {
    const ok = await confirm({
      title: t("common:actions.delete"),
      message: t("manage.deleteFacetBody", { name: actor?.name ?? "" }),
      confirmLabel: t("common:actions.delete"),
    });
    if (!ok) return;
    deleteMutation.mutate({ path: { kind: "actor", facet_id: id } });
  }

  const items = useMemo(() => data?.pages.flatMap((p) => p.items) ?? [], [data]);
  const total = data?.pages[0]?.total ?? 0;

  if (!validId) {
    return (
      <Text c="red" size="sm">
        {t("common:status.error")}
      </Text>
    );
  }

  return (
    <Stack gap="lg">
      <Breadcrumbs>
        <Link to="/actors" search={browseSearch}>
          <Anchor size="sm">{t("actors.title")}</Anchor>
        </Link>
        {actor && (
          <Text size="sm" c="dimmed">
            {actor.name}
          </Text>
        )}
      </Breadcrumbs>

      {actorLoading && !actor ? (
        <Loader size="sm" />
      ) : actor ? (
        <ActorHero
          actor={actor}
          scrapePending={scrapeMutation.isPending}
          clearPending={clearMutation.isPending}
          lockProps={lockProps}
          lockedFields={lockedFields}
          allLocked={allLocked}
          locksPending={lockMutation.isPending}
          onToggleLock={toggleLock}
          onApplyLocks={applyLocks}
          onScrape={(useCache) =>
            scrapeMutation.mutate({
              body: { submissions: [{ type: "actor_scrape", actor_id: id, use_cache: useCache }] },
            })
          }
          onEdit={() => setEditOpen(true)}
          onCrop={() => setCropOpen(true)}
          onClear={() => void handleClear()}
          onDelete={() => void handleDelete()}
          onSetDisplay={(alias) => void handleSetDisplay(alias)}
          translatingOverview={translatingOverview}
          onTranslateOverview={() => void handleManualTranslateOverview()}
          navigation={
            actorNavigation && currentActorIndex >= 0
              ? {
                  position: currentActorIndex + 1,
                  total: actorNavigation.total,
                  previousDisabled: editOpen || currentActorIndex === 0,
                  nextDisabled: editOpen || currentActorIndex >= actorNavigation.ids.length - 1,
                  onPrevious: () => navigateToActorIndex(currentActorIndex - 1),
                  onNext: () => navigateToActorIndex(currentActorIndex + 1),
                }
              : undefined
          }
        />
      ) : null}

      <Group gap="sm" align="center" wrap="wrap" style={{ minWidth: 0 }}>
        <Divider
          label={t("actors.filmography", { count: total })}
          labelPosition="left"
          style={{ flex: "1 1 12rem" }}
        />
        <Button
          variant="default"
          size="sm"
          leftSection={<IconPhoto size={16} />}
          onClick={() =>
            setActorWorksImageMode(actorWorksImageMode === "poster" ? "cover" : "poster")
          }
        >
          {t(actorWorksImageMode === "poster" ? "detail.fields.poster" : "detail.fields.cover")}
        </Button>
        <SortMenu
          options={METADATA_SORT_OPTIONS.map((option) => ({
            value: option.value,
            label: t(option.labelKey),
          }))}
          sortBy={actorWorksSort.sort_by}
          order={actorWorksSort.order}
          defaultSortBy={DEFAULT_METADATA_SORT_PREFERENCE.sort_by}
          defaultOrder={DEFAULT_METADATA_SORT_PREFERENCE.order}
          onChange={(sortBy, order) => setActorWorksSort({ sort_by: sortBy, order })}
        />
      </Group>

      <PosterGrid
        items={items}
        loading={isLoading && items.length === 0}
        emptyMessage={t("empty")}
        actorBirthday={actor?.birthday}
        imageUrlOf={
          actorWorksImageMode === "cover"
            ? (item) => item.cover_url ?? item.cover_urls?.[0] ?? null
            : undefined
        }
        cardSize={actorWorksImageMode === "cover" ? "xxl" : "default"}
        imageRatioOf={actorWorksImageMode === "cover" ? () => 16 / 9 : undefined}
        defaultImageRatio={actorWorksImageMode === "cover" ? 16 / 9 : 0.7}
        imageFit="cover"
      />

      {items.length > 0 && (
        <InfiniteScrollSentinel
          hasNextPage={Boolean(hasNextPage)}
          isFetchingNextPage={isFetchingNextPage}
          fetchNextPage={() => void fetchNextPage()}
          loadedLabel={t("common:pagination.loadedOfTotal", { loaded: items.length, total })}
        />
      )}

      {actor && (
        <ActorEditDialog
          actor={actor}
          opened={editOpen}
          onClose={() => setEditOpen(false)}
          saving={updateMutation.isPending}
          onSave={(body) => updateMutation.mutate({ path: { actor_id: id }, body })}
        />
      )}

      {actor && (actor.image_urls?.[0] ?? "") !== "" && (
        <ActorAvatarCropDialog
          opened={cropOpen}
          onClose={() => setCropOpen(false)}
          actorId={actor.id}
          imageUrl={actor.image_urls?.[0] ?? ""}
          onSuccess={invalidate}
        />
      )}
    </Stack>
  );
}

type ActorUncollectedBuildResult = {
  matched: number;
  added: number;
  already_in_list: number;
  already_collected: number;
  unavailable: number;
  build_mode: "incremental" | "full";
};

type ActorBuildMode = "japanese-censored" | "japanese-dvd" | "japanese-streaming" | "western";
type ActorBuildStatusMode =
  | "western"
  | "dmm"
  | "aventertainments"
  | "10mu+1pon+paco"
  | "heyzo"
  | "caribbeancom";

const ACTOR_BUILD_MODES = [
  { value: "japanese-censored", label: "有码" },
  { value: "japanese-dvd", label: "无码DVD" },
  { value: "japanese-streaming", label: "无码流媒体" },
  { value: "western", label: "欧美" },
];

type StreamingBuildSource = "10mu+1pon+paco" | "caribbeancom" | "heyzo";

const STREAMING_BUILD_SOURCES: { value: StreamingBuildSource; label: string }[] = [
  { value: "10mu+1pon+paco", label: "10mu+1pon+paco" },
  { value: "caribbeancom", label: "Caribbeancom" },
  { value: "heyzo", label: "HEYZO" },
];

function showBuildFailure(error: unknown) {
  const reason = error instanceof Error && error.message.trim() ? error.message : "未知原因";
  notifications.show({ color: "red", message: `建档失败：${reason}` });
}

function saveActorBuildResult(
  module: UncollectedBuildModule,
  mode: "incremental" | "full",
  result: ActorUncollectedBuildResult,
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

async function requestUncollectedJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(url, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? response.statusText);
  }
  return (await response.json()) as T;
}

function ActorUncollectedBuilder({ actor }: { actor: ActorResponse }) {
  const queryClient = useQueryClient();
  const actorName = actor.name;
  const [mode, setMode] = useState<ActorBuildMode>(() =>
    /[\u3040-\u30ff\u3400-\u9fff]/u.test(actorName) ? "japanese-censored" : "western",
  );
  const [numberQuery, setNumberQuery] = useState("");
  const [source, setSource] = useState<StreamingBuildSource>("10mu+1pon+paco");
  const [tag, setTag] = useState("");
  const performer = actorName.trim();
  const statusMode: ActorBuildStatusMode =
    mode === "western"
      ? "western"
      : mode === "japanese-censored"
        ? "dmm"
        : mode === "japanese-dvd"
          ? "aventertainments"
          : source;
  const theporndbPerformerId = actor.provider_ids?.theporndb ?? "";
  const statusIdentity = statusMode === "western" ? theporndbPerformerId : actorName;
  const statusQueryKey = ["uncollected-scene-status", statusIdentity, statusMode];
  const invalidateActorBuildStatus = () =>
    void queryClient.invalidateQueries({ queryKey: statusQueryKey });
  const statusQuery = useQuery({
    queryKey: statusQueryKey,
    queryFn: () =>
      requestUncollectedJson<{ exists: boolean }>(
        "/api/uncollected-scenes/status?" +
          (statusMode === "western"
            ? "theporndb_performer_id=" + encodeURIComponent(theporndbPerformerId)
            : "actor_name=" + encodeURIComponent(actorName)) +
          "&mode=" +
          encodeURIComponent(statusMode),
      ),
    enabled: statusMode === "western" ? /^\d+$/.test(theporndbPerformerId) : Boolean(actorName),
  });
  const westernBuildMutation = useMutation({
    mutationFn: (buildMode: "incremental" | "full") =>
      requestUncollectedJson<ActorUncollectedBuildResult>(
        "/api/theporndb-scenes/build-uncollected",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            performer,
            studio: numberQuery.trim(),
            tag: tag.trim(),
            record_actor_name: performer,
            theporndb_performer_id: actor.provider_ids?.theporndb ?? null,
            build_mode: buildMode,
          }),
        },
      ),
    onSuccess: (result, buildMode) => {
      saveActorBuildResult("western", buildMode, result);
      invalidateActorBuildStatus();
      void queryClient.invalidateQueries({ queryKey: ["uncollected-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-scene-facets"] });
    },
    onError: (error) => showBuildFailure(error),
  });

  const dmmBuildMutation = useMutation({
    mutationFn: (buildMode: "incremental" | "full") =>
      requestUncollectedJson<ActorUncollectedBuildResult>("/api/uncollected-dmm-scenes/build", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          performer,
          tag: tag.trim(),
          build_mode: buildMode,
        }),
      }),
    onSuccess: (result, buildMode) => {
      saveActorBuildResult("dmm", buildMode, result);
      invalidateActorBuildStatus();
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-dmm-scene-facets"] });
    },
    onError: (error) => showBuildFailure(error),
  });

  const aventertainmentsBuildMutation = useMutation({
    mutationFn: (buildMode: "incremental" | "full") =>
      requestUncollectedJson<ActorUncollectedBuildResult>(
        "/api/uncollected-aventertainments/build",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            performer,
            tag: "",
            build_mode: buildMode,
          }),
        },
      ),
    onSuccess: (result, buildMode) => {
      saveActorBuildResult("aventertainments", buildMode, result);
      invalidateActorBuildStatus();
      void queryClient.invalidateQueries({ queryKey: ["uncollected-aventertainments-scenes"] });
      void queryClient.invalidateQueries({
        queryKey: ["uncollected-aventertainments-scene-facets"],
      });
    },
    onError: (error) => showBuildFailure(error),
  });

  const streamingBuildMutation = useMutation({
    mutationFn: (buildMode: "incremental" | "full") =>
      requestUncollectedJson<ActorUncollectedBuildResult>("/api/uncollected-streaming/build", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          performer,
          tag: "",
          source,
          build_mode: buildMode,
        }),
      }),
    onSuccess: (result, buildMode) => {
      saveActorBuildResult("streaming", buildMode, result);
      invalidateActorBuildStatus();
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scenes"] });
      void queryClient.invalidateQueries({ queryKey: ["uncollected-streaming-scene-facets"] });
    },
    onError: (error) => showBuildFailure(error),
  });

  function handleBuild(modeType: "incremental" | "full") {
    if (mode === "japanese-censored") {
      dmmBuildMutation.mutate(modeType);
      return;
    }
    if (mode === "japanese-dvd") {
      aventertainmentsBuildMutation.mutate(modeType);
      return;
    }
    if (mode === "western") {
      westernBuildMutation.mutate(modeType);
      return;
    }
    if (mode === "japanese-streaming") {
      streamingBuildMutation.mutate(modeType);
      return;
    }
    const modeLabel = modeType === "incremental" ? "增量建档" : "完整建档";
    notifications.show({
      color: "blue",
      message: `${modeLabel}界面已就绪；当前模块的检索接口将在字段核对后接入`,
    });
  }

  return (
    <Stack gap={5} mt="xs" w="100%">
      <Group gap={6} justify="space-between">
        <Badge
          size="sm"
          color={
            statusQuery.isLoading || statusQuery.isError
              ? "gray"
              : statusQuery.data?.exists
                ? "green"
                : "yellow"
          }
          variant="light"
        >
          {statusQuery.isLoading
            ? "检查建档状态…"
            : statusQuery.isError
              ? "状态读取失败"
              : statusQuery.data?.exists
                ? "已建档"
                : "未建档"}
        </Badge>
      </Group>
      <Select
        size="xs"
        placeholder="选择建档模式"
        aria-label="建档模式"
        data={ACTOR_BUILD_MODES}
        value={mode}
        onChange={(value) => {
          if (value) {
            setMode(value as ActorBuildMode);
            setNumberQuery("");
            setSource("10mu+1pon+paco");
            setTag("");
          }
        }}
        allowDeselect={false}
      />
      <Group gap={6} grow wrap="nowrap">
        {mode === "japanese-dvd" ? (
          <Text size="xs" c="dimmed">
            将直接使用当前演员名称检索 AVEntertainments 无码 DVD 作品
          </Text>
        ) : mode === "japanese-censored" ? (
          <TextInput
            size="xs"
            placeholder="TAG：逗号表示 OR 空格表示 AND"
            aria-label="TAG"
            value={tag}
            onChange={(event) => setTag(event.currentTarget.value)}
            style={{ flex: 1 }}
          />
        ) : (
          <>
            {mode === "japanese-streaming" ? (
              <Select
                size="xs"
                placeholder="刮削源"
                aria-label="刮削源"
                data={STREAMING_BUILD_SOURCES}
                value={source}
                onChange={(value) => {
                  if (value) setSource(value as StreamingBuildSource);
                }}
                searchable
              />
            ) : mode === "western" ? (
              <TextInput
                size="xs"
                placeholder="制作商"
                aria-label="制作商"
                value={numberQuery}
                onChange={(event) => setNumberQuery(event.currentTarget.value)}
              />
            ) : (
              <TextInput
                size="xs"
                placeholder="番号"
                aria-label="番号"
                value={numberQuery}
                onChange={(event) => setNumberQuery(event.currentTarget.value)}
              />
            )}
            {mode !== "japanese-streaming" && (
              <TextInput
                size="xs"
                placeholder="TAG"
                aria-label="TAG"
                value={tag}
                onChange={(event) => setTag(event.currentTarget.value)}
              />
            )}
          </>
        )}
      </Group>
      <Group justify="space-between" wrap="nowrap">
        <Button
          size="xs"
          variant="default"
          onClick={() => handleBuild("incremental")}
          loading={
            mode === "western"
              ? westernBuildMutation.isPending
              : mode === "japanese-censored"
                ? dmmBuildMutation.isPending
                : mode === "japanese-dvd"
                  ? aventertainmentsBuildMutation.isPending
                  : mode === "japanese-streaming" && streamingBuildMutation.isPending
          }
          disabled={!performer}
        >
          增量建档
        </Button>
        <Button
          size="xs"
          onClick={() => handleBuild("full")}
          loading={
            mode === "western"
              ? westernBuildMutation.isPending
              : mode === "japanese-censored"
                ? dmmBuildMutation.isPending
                : mode === "japanese-dvd"
                  ? aventertainmentsBuildMutation.isPending
                  : mode === "japanese-streaming" && streamingBuildMutation.isPending
          }
          disabled={!performer}
        >
          完整建档
        </Button>
      </Group>
    </Stack>
  );
}

function ActorHero({
  actor,
  scrapePending,
  clearPending,
  lockProps,
  lockedFields,
  allLocked,
  locksPending,
  onToggleLock,
  onApplyLocks,
  onScrape,
  onEdit,
  onCrop,
  onClear,
  onDelete,
  onSetDisplay,
  translatingOverview,
  onTranslateOverview,
  navigation,
}: {
  actor: ActorResponse;
  scrapePending: boolean;
  clearPending: boolean;
  lockProps: (field: ActorField) => LockProps<ActorField>;
  lockedFields: ReadonlySet<ActorField>;
  allLocked: boolean;
  locksPending: boolean;
  onToggleLock: (field: ActorField) => void;
  onApplyLocks: (fields: readonly ActorField[]) => void;
  onScrape: (useCache: CacheKind[]) => void;
  onEdit: () => void;
  onCrop: () => void;
  onClear: () => void;
  onDelete: () => void;
  onSetDisplay: (alias: string) => void;
  translatingOverview: boolean;
  onTranslateOverview: () => void;
  navigation?: {
    position: number;
    total: number;
    previousDisabled: boolean;
    nextDisabled: boolean;
    onPrevious: () => void;
    onNext: () => void;
  };
}) {
  const { t } = useTranslation(["metadata", "common"]);
  const [lightboxOpen, lightbox] = useDisclosure(false);
  const imageUrls = actor.image_urls ?? [];
  const primaryImage = imageUrls[0];
  const aliases = actor.aliases ?? [];
  const sourceUrls = Object.entries(actor.source_urls ?? {}).filter(
    ([, url]) => typeof url === "string" && /^https?:\/\//i.test(url),
  );
  const measurements = [actor.bust, actor.waist, actor.hip].every((v) => v == null)
    ? null
    : `${actor.bust ?? "-"} / ${actor.waist ?? "-"} / ${actor.hip ?? "-"}`;
  const measurementLocked = (["bust", "waist", "hip"] as const).some((field) =>
    lockedFields.has(field),
  );
  const age = ageFromBirthday(actor.birthday);
  const birthdayLabel = actor.birthday
    ? age != null
      ? t("actors.birthdayWithAge", { date: actor.birthday, age })
      : actor.birthday
    : null;

  return (
    <Group align="flex-start" gap="xl" wrap="wrap" style={{ minWidth: 0 }}>
      <Box w={AVATAR_WIDTH} style={{ flexShrink: 0 }}>
        {primaryImage ? (
          <Box
            component="button"
            type="button"
            onClick={lightbox.open}
            style={{
              padding: 0,
              border: "none",
              background: "none",
              cursor: "zoom-in",
              lineHeight: 0,
              borderRadius: "var(--mantine-radius-md)",
              overflow: "hidden",
              display: "block",
            }}
          >
            <ProxyImage
              src={proxyImageUrl(primaryImage) ?? primaryImage}
              alt={actor.name}
              referrerPolicy="no-referrer"
              loading="lazy"
              style={{
                display: "block",
                width: rem(AVATAR_WIDTH),
                maxHeight: rem(360),
                objectFit: "cover",
                borderRadius: "var(--mantine-radius-md)",
              }}
              placeholder={
                <div
                  aria-hidden
                  style={{
                    width: rem(AVATAR_WIDTH),
                    height: rem(NO_PHOTO_HEIGHT),
                    borderRadius: "var(--mantine-radius-md)",
                    background: "var(--mantine-color-default-hover)",
                  }}
                />
              }
              onError={(e) => {
                const img = e.currentTarget;
                // Mantine Image fallbackSrc 等价行为: 失败时替换为空白 SVG
                if (img.src !== FALLBACK_IMAGE_SRC) img.src = FALLBACK_IMAGE_SRC;
              }}
            />
          </Box>
        ) : (
          <Box
            w={AVATAR_WIDTH}
            h={NO_PHOTO_HEIGHT}
            bg="var(--mantine-color-default-hover)"
            style={{
              borderRadius: "var(--mantine-radius-md)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <Text c="dimmed" size="sm">
              {t("actors.noPhoto")}
            </Text>
          </Box>
        )}
        {primaryImage && (
          <Button
            size="xs"
            variant="light"
            leftSection={<IconCrop size={14} />}
            mt="xs"
            fullWidth
            onClick={onCrop}
          >
            {t("actors.cropAvatar.action")}
          </Button>
        )}
        <Box mt="xs">
          <LockChip label={t("actors.imagesEdit")} {...lockProps("image_urls")} />
        </Box>
        <ActorUncollectedBuilder key={actor.id} actor={actor} />
      </Box>

      {/* basis 不能为 0: 换行按 flex-basis 判定, 取 0 时信息列永不换行, 窄屏只会被压成几十像素宽. */}
      <Stack gap="sm" style={{ flex: "1 1 20rem", minWidth: 0 }}>
        <Group justify="space-between" align="center" gap="sm" wrap="wrap">
          <Group gap="sm" align="center" wrap="wrap">
            <Title order={2}>{actor.name}</Title>
            <Badge size="lg" variant="light">
              {t("browse.count", { count: actor.count })}
            </Badge>
            <Badge size="lg" variant="outline" style={{ textTransform: "none" }}>
              {t(`browse.person.gender_${actor.gender ?? "unknown"}`)}
            </Badge>
            <LockToggle {...lockProps("gender")} />
          </Group>
          {navigation && (
            <Group gap="xs" align="center" wrap="nowrap">
              <Button
                size="xs"
                variant="default"
                leftSection={<IconChevronLeft size={14} />}
                disabled={navigation.previousDisabled}
                onClick={navigation.onPrevious}
              >
                上一位
              </Button>
              <Text size="xs" c="dimmed" ff="monospace" style={{ whiteSpace: "nowrap" }}>
                {navigation.position} / {navigation.total}
              </Text>
              <Button
                size="xs"
                variant="default"
                rightSection={<IconChevronRight size={14} />}
                disabled={navigation.nextDisabled}
                onClick={navigation.onNext}
              >
                下一位
              </Button>
            </Group>
          )}
        </Group>

        {(actor.gender ?? "unknown") === "unknown" && (
          <Text size="xs" c="dimmed">
            {t("actors.genderUnknownHint")}
          </Text>
        )}

        {(aliases.length > 0 || lockedFields.has("aliases")) && (
          <FieldBlock label={t("browse.person.aliases")} lock={lockProps("aliases")}>
            {aliases.length > 0 ? (
              <AliasTags values={aliases} onSetDisplay={onSetDisplay} />
            ) : (
              <EmptyValue />
            )}
          </FieldBlock>
        )}
        {(birthdayLabel || lockedFields.has("birthday")) && (
          <FieldBlock label={t("browse.person.birthday")} lock={lockProps("birthday")}>
            {birthdayLabel ? <Text size="sm">{birthdayLabel}</Text> : <EmptyValue />}
          </FieldBlock>
        )}
        {(actor.birthplace || lockedFields.has("birthplace")) && (
          <FieldBlock label={t("browse.person.birthplace")} lock={lockProps("birthplace")}>
            {actor.birthplace ? <Text size="sm">{actor.birthplace}</Text> : <EmptyValue />}
          </FieldBlock>
        )}
        {(actor.blood_type || lockedFields.has("blood_type")) && (
          <FieldBlock label={t("browse.person.bloodType")} lock={lockProps("blood_type")}>
            {actor.blood_type ? <Text size="sm">{actor.blood_type}</Text> : <EmptyValue />}
          </FieldBlock>
        )}
        {(actor.height != null || lockedFields.has("height")) && (
          <FieldBlock label={t("browse.person.height")} lock={lockProps("height")}>
            {actor.height != null ? (
              <Text size="sm">{t("browse.person.cm", { value: actor.height })}</Text>
            ) : (
              <EmptyValue />
            )}
          </FieldBlock>
        )}
        {(measurements || measurementLocked) && (
          <div>
            <Group gap={4} wrap="nowrap" align="center" mb={4}>
              <Text size="xs" c="dimmed">
                {t("browse.person.measurements")}
              </Text>
              <LockToggle {...lockProps("bust")} />
              <LockToggle {...lockProps("waist")} />
              <LockToggle {...lockProps("hip")} />
            </Group>
            <Text size="sm">{measurements ?? "- / - / -"}</Text>
          </div>
        )}
        {(actor.cup || lockedFields.has("cup")) && (
          <FieldBlock label={t("browse.person.cup")} lock={lockProps("cup")}>
            {actor.cup ? <Text size="sm">{actor.cup}</Text> : <EmptyValue />}
          </FieldBlock>
        )}
        {(actor.tagline || lockedFields.has("tagline")) && (
          <FieldBlock label={t("browse.person.tagline")} lock={lockProps("tagline")}>
            {actor.tagline ? <Text size="sm">{actor.tagline}</Text> : <EmptyValue />}
          </FieldBlock>
        )}
        {sourceUrls.length > 0 && (
          <FieldBlock label={t("detail.fields.sourceUrls")}>
            <Group gap={6}>
              {sourceUrls.map(([site, url]) => (
                <Badge
                  key={site}
                  component="a"
                  href={url}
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
                  {site}
                </Badge>
              ))}
            </Group>
          </FieldBlock>
        )}
        {(actor.overview || lockedFields.has("overview")) && (
          <FieldBlock
            label={t("browse.person.overview")}
            lock={lockProps("overview")}
            action={
              actor.overview ? (
                <Tooltip label={t("detail.manualTranslateOverview")}>
                  <ActionIcon
                    variant="subtle"
                    size="xs"
                    color="blue"
                    aria-label={t("detail.manualTranslateOverview")}
                    loading={translatingOverview}
                    disabled={translatingOverview}
                    onClick={onTranslateOverview}
                  >
                    <IconLanguage size={14} />
                  </ActionIcon>
                </Tooltip>
              ) : undefined
            }
          >
            {actor.overview ? (
              <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>
                {actor.overview}
              </Text>
            ) : (
              <EmptyValue />
            )}
          </FieldBlock>
        )}

        <FieldBlock label={t("detail.userTags")}>
          <ActorUserTags actorId={actor.id} attached={actor.user_tags ?? []} />
        </FieldBlock>

        <Group gap="xs" pt="xs">
          <Menu shadow="md" position="bottom-start">
            <Menu.Target>
              <Button
                size="xs"
                variant="light"
                leftSection={<IconRefresh size={14} />}
                loading={scrapePending}
              >
                {t("browse.scrapeActor")}
              </Button>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={() => onScrape(["metadata", "trans"])}>
                <Text size="sm">{t("common:actions.scrapeNormal")}</Text>
                <Text size="xs" c="dimmed">
                  {t("common:actions.scrapeNormalDesc")}
                </Text>
              </Menu.Item>
              <Menu.Item onClick={() => onScrape([])}>
                <Text size="sm">{t("common:actions.scrapeForce")}</Text>
                <Text size="xs" c="dimmed">
                  {t("common:actions.scrapeForceDesc")}
                </Text>
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
          <Link
            to="/meta"
            search={metaSearchForFacet("actor", actor.id)}
            style={{ textDecoration: "none" }}
          >
            <Button
              size="xs"
              variant="light"
              leftSection={<IconFilter size={14} />}
              component="span"
            >
              {t("actors.goToLibrary")}
            </Button>
          </Link>
          <Button size="xs" variant="light" leftSection={<IconPencil size={14} />} onClick={onEdit}>
            {t("common:actions.edit")}
          </Button>
          <Menu shadow="md" position="bottom-start">
            <Menu.Target>
              <Button
                size="xs"
                variant="light"
                color={allLocked ? "yellow" : "gray"}
                leftSection={<IconLock size={14} />}
                loading={locksPending}
              >
                {t("actors.lockManage")}
              </Button>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={() => onApplyLocks(allLocked ? [] : LOCKABLE_ACTOR_FIELDS)}>
                {allLocked ? t("lock.clearAll") : t("lock.all")}
              </Menu.Item>
              <Menu.Divider />
              {LOCKABLE_ACTOR_FIELDS.map((field) => (
                <Menu.Item
                  key={field}
                  onClick={() => onToggleLock(field)}
                  leftSection={
                    lockedFields.has(field) ? <IconLock size={14} /> : <IconLockOpen size={14} />
                  }
                  rightSection={lockedFields.has(field) ? <IconCheck size={14} /> : undefined}
                >
                  {t(ACTOR_FIELD_LABEL_KEY[field])}
                </Menu.Item>
              ))}
            </Menu.Dropdown>
          </Menu>
          <Button
            size="xs"
            variant="light"
            leftSection={<IconEraser size={14} />}
            loading={clearPending}
            onClick={onClear}
          >
            {t("actors.clearPerson")}
          </Button>
          <Button
            size="xs"
            variant="light"
            color="red"
            leftSection={<IconTrash size={14} />}
            onClick={onDelete}
          >
            {t("common:actions.delete")}
          </Button>
        </Group>
      </Stack>

      {lightboxOpen && imageUrls.length > 0 && (
        <FanartLightbox images={imageUrls} initialIndex={0} onClose={lightbox.close} />
      )}
    </Group>
  );
}

function AliasTags({
  values,
  onSetDisplay,
}: {
  values: string[];
  onSetDisplay: (alias: string) => void;
}) {
  return (
    <Group gap={6}>
      {values.map((value) => (
        <Button
          key={value}
          variant="light"
          size="compact-sm"
          style={{ textTransform: "none", fontWeight: 500 }}
          rightSection={<IconStar size={12} />}
          onClick={() => onSetDisplay(value)}
        >
          {value}
        </Button>
      ))}
    </Group>
  );
}

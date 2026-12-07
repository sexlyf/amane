import { ActionIcon, Badge, Group } from "@mantine/core";
import { IconX } from "@tabler/icons-react";
import type { FacetKind } from "@/client/types.gen";
import { FacetBadge } from "@/components/media/facet-badge";

interface UncollectedFilterChipProps {
  kind: Extract<FacetKind, "actor" | "studio"> | "number";
  label: string;
  onRemove: () => void;
}

/** 未收录筛选的已选条件标签; 演员/制作商复用片库 facet 颜色, 番号沿用片库普通筛选标签. */
export function UncollectedFilterChip({
  kind,
  label,
  onRemove,
}: UncollectedFilterChipProps) {
  return (
    <Group gap={4} wrap="nowrap">
      {kind === "number" ? (
        <Badge variant="outline" tt="none" title={label}>
          {label}
        </Badge>
      ) : (
        <FacetBadge kind={kind} id={null} name={label} variant="outline" />
      )}
      <ActionIcon
        size="sm"
        variant="subtle"
        color="gray"
        onClick={onRemove}
        aria-label={`移除${label}`}
      >
        <IconX size={14} />
      </ActionIcon>
    </Group>
  );
}

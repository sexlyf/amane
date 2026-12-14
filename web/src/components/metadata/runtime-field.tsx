import { Group, NumberInput, Text } from "@mantine/core";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { SchemaFormInstance } from "@/components/schema-form/schema";
import { FieldChrome } from "@/components/schema-form/fields/field-chrome";

type RuntimeParts = [string, string, string];

function splitRuntime(value: unknown): RuntimeParts {
  if (typeof value !== "string") return ["", "", ""];
  const match = /^(\d{2,}):(\d{2}):(\d{2})$/.exec(value);
  return match ? [match[1], match[2], match[3]] : ["", "", ""];
}

function normalizedPart(value: string, max: number): string {
  const numeric = Number(value);
  const bounded = Number.isFinite(numeric) ? Math.min(max, Math.max(0, Math.trunc(numeric))) : 0;
  return String(bounded).padStart(2, "0");
}

interface RuntimeInputsProps {
  value: unknown;
  onChange: (value: string | null) => void;
  label: string;
}

function RuntimeInputs({ value, onChange, label }: RuntimeInputsProps) {
  const id = useId();
  const [parts, setParts] = useState<RuntimeParts>(() => splitRuntime(value));
  const lastLocalValue = useRef<unknown>(undefined);

  useEffect(() => {
    if (value !== lastLocalValue.current) {
      setParts(splitRuntime(value));
      lastLocalValue.current = value;
    }
  }, [value]);

  const updatePart = (index: number, inputValue: string | number) => {
    const next = [...parts] as RuntimeParts;
    next[index] = inputValue === "" ? "" : String(inputValue);
    setParts(next);

    if (next.every((part) => part === "")) {
      lastLocalValue.current = null;
      onChange(null);
      return;
    }

    const canonical = next
      .map((part, partIndex) => normalizedPart(part, partIndex === 0 ? 9999 : 59))
      .join(":");
    lastLocalValue.current = canonical;
    onChange(canonical);
  };

  const input = (index: number, unit: string, max: number) => (
    <NumberInput
      key={unit}
      id={index === 0 ? id + "-hours" : id + "-" + unit.toLowerCase()}
      value={parts[index]}
      placeholder="00"
      min={0}
      max={max}
      allowDecimal={false}
      allowNegative={false}
      clampBehavior="strict"
      hideControls
      rightSection={
        <Text size="xs" c="dimmed">
          {unit}
        </Text>
      }
      rightSectionWidth={22}
      rightSectionPointerEvents="none"
      onChange={(next) => updatePart(index, next)}
      onBlur={() => {
        const part = parts[index];
        if (part !== "") {
          const next = [...parts] as RuntimeParts;
          next[index] = normalizedPart(part, max);
          setParts(next);
        }
      }}
      style={{ flex: 1, minWidth: 0 }}
    />
  );

  return (
    <FieldChrome label={label} htmlFor={id + "-hours"}>
      <Group gap="xs" wrap="nowrap" style={{ width: "100%" }}>
        {input(0, "H", 9999)}
        <Text c="dimmed">:</Text>
        {input(1, "M", 59)}
        <Text c="dimmed">:</Text>
        {input(2, "S", 59)}
      </Group>
    </FieldChrome>
  );
}

interface RuntimeFieldProps {
  name: string;
  form: SchemaFormInstance;
}

export function RuntimeField({ name, form }: RuntimeFieldProps) {
  const { t } = useTranslation("metadata");
  return (
    <form.Field name={name}>
      {(field) => (
        <RuntimeInputs
          value={field.state.value}
          onChange={(value) => field.handleChange(value)}
          label={t("detail.fields.runtime")}
        />
      )}
    </form.Field>
  );
}

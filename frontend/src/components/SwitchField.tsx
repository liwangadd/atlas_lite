import { Switch } from "antd";

interface SwitchFieldProps {
  /** 由 Form.Item 通过 valuePropName="checked" 注入。 */
  checked?: boolean;
  /** 由 Form.Item 注入。 */
  onChange?: (checked: boolean) => void;
  label: string;
}

/**
 * 表单内的开关行：左侧标签、右侧开关。
 * 供 Form.Item 以 valuePropName="checked" 包裹使用，透传 checked / onChange。
 */
export function SwitchField({ checked, onChange, label }: SwitchFieldProps) {
  return (
    <div className="field-switch-row">
      <span className="field-switch-label">{label}</span>
      <Switch checked={checked} onChange={onChange} />
    </div>
  );
}

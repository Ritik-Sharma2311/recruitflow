import { useState } from "react";
import Icon from "./Icon";

export default function PasswordInput({ value, onChange, ...props }) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="input-icon">
      <Icon name="lock" size={16} />
      <input
        className="input"
        type={visible ? "text" : "password"}
        value={value}
        onChange={onChange}
        {...props}
      />
      <button
        type="button"
        className="input-action"
        onClick={() => setVisible((v) => !v)}
        aria-label={visible ? "Hide password" : "Show password"}
      >
        <Icon name={visible ? "eyeOff" : "eye"} size={16} />
      </button>
    </div>
  );
}

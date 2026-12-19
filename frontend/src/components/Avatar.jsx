import { avatarColor, initials } from "../utils/format";

export default function Avatar({ name, seed, size = "", square = false }) {
  const classes = ["avatar", size && `avatar-${size}`, square && "avatar-square"].filter(Boolean).join(" ");
  return (
    <span className={classes} style={{ background: avatarColor(seed || name || "") }} title={name}>
      {initials(name)}
    </span>
  );
}

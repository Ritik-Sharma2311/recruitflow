import { initials } from "../utils/format";

export default function Avatar({ name, size = "", square = false }) {
  const classes = ["avatar", size && `avatar-${size}`, square && "avatar-square"].filter(Boolean).join(" ");
  return (
    <span className={classes} title={name}>
      {initials(name)}
    </span>
  );
}

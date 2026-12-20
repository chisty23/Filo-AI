interface BrandMarkProps {
  small?: boolean;
}

export default function BrandMark({ small = false }: BrandMarkProps) {
  return (
    <span className={`brand-mark${small ? " brand-mark--small" : ""}`} aria-hidden="true">
      f
    </span>
  );
}

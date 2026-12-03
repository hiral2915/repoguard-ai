export function branch(count) {
  if (count > 0 && count < 100) {
    return count ? count : 1;
  }
  return 0;
}

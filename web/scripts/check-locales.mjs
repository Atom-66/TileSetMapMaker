import { en } from '../src/content/en.ts';
import { pl } from '../src/content/pl.ts';

const issues = [];

function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function formatPath(path) {
  return path.length ? path.join('.') : '(root)';
}

function compare(left, right, path = []) {
  const here = formatPath(path);

  if (Array.isArray(left) || Array.isArray(right)) {
    if (!Array.isArray(left) || !Array.isArray(right)) {
      issues.push(`${here}: expected an array in both locales`);
      return;
    }

    if (left.length !== right.length) {
      issues.push(`${here}: array length ${left.length} (en) !== ${right.length} (pl)`);
      return;
    }

    left.forEach((value, index) => compare(value, right[index], [...path, String(index)]));
    return;
  }

  if (isPlainObject(left) || isPlainObject(right)) {
    if (!isPlainObject(left) || !isPlainObject(right)) {
      issues.push(`${here}: expected an object in both locales`);
      return;
    }

    const leftKeys = Object.keys(left).sort();
    const rightKeys = Object.keys(right).sort();
    const onlyLeft = leftKeys.filter((key) => !rightKeys.includes(key));
    const onlyRight = rightKeys.filter((key) => !leftKeys.includes(key));

    onlyLeft.forEach((key) => issues.push(`${formatPath([...path, key])}: missing in pl`));
    onlyRight.forEach((key) => issues.push(`${formatPath([...path, key])}: missing in en`));

    leftKeys
      .filter((key) => rightKeys.includes(key))
      .forEach((key) => compare(left[key], right[key], [...path, key]));
    return;
  }

  if (typeof left !== typeof right) {
    issues.push(`${here}: type ${typeof left} (en) !== ${typeof right} (pl)`);
    return;
  }

  if (typeof left === 'string' && left.trim().length === 0) {
    issues.push(`${here} (en): empty string`);
  }

  if (typeof right === 'string' && right.trim().length === 0) {
    issues.push(`${here} (pl): empty string`);
  }
}

compare(en, pl);

if (en.locale !== 'en' || pl.locale !== 'pl') {
  issues.push('locale: expected en/pl locale identifiers');
}

if (en.common.languageCode === pl.common.languageCode) {
  issues.push('common.languageCode: language switcher labels must differ between locales');
}

for (const [locale, content] of [
  ['en', en],
  ['pl', pl],
]) {
  const { image, imageAlt } = content.showcase.preview;

  if (image !== null && (typeof image !== 'string' || !image.startsWith('/'))) {
    issues.push(`showcase.preview.image (${locale}): expected null or a root-relative path`);
  }

  if (image !== null && (typeof imageAlt !== 'string' || imageAlt.trim().length === 0)) {
    issues.push(`showcase.preview.imageAlt (${locale}): required when showcase.preview.image is set`);
  }
}

if (issues.length > 0) {
  console.error(`Locale check failed with ${issues.length} issue(s):`);
  issues.forEach((issue) => console.error(`  - ${issue}`));
  process.exit(1);
}

console.log('Locale check passed: EN and PL content are in sync.');

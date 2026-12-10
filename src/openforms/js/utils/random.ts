const usedKeys: Set<string> = new Set([]);

const getUniqueRandomString = (length: number = 7): string => {
  let randomString: string;
  do {
    randomString = getRandomString(length);
  } while (usedKeys.has(randomString));
  usedKeys.add(randomString);
  return randomString;
};

// Inspired on FormioUtils.getRandomComponentId and react-key-string
const getRandomString = (length: number = 7): string => {
  return `e${Math.random().toString(36).substring(length)}`;
};

export {getRandomString, getUniqueRandomString};

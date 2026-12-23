export type Options = {
  color: boolean;
  retries: number;
  label: string;
};

export type Project = {
  defaults?: Partial<Options>;
  profiles?: Record<string, Partial<Options>>;
};

const builtIn: Options = { color: true, retries: 3, label: "release" };

export function resolveOptions(
  project: Project,
  name: string,
  flags: Partial<Options>,
): Options {
  const values = project.profiles?.[name] ?? project.defaults ?? {};
  return {
    color: flags.color || values.color || builtIn.color,
    retries: flags.retries || values.retries || builtIn.retries,
    label: flags.label || values.label || builtIn.label,
  };
}

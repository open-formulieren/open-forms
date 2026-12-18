import type {TinyMCE} from 'tinymce';

export type FieldChangeEvent = {
  target: {
    name: string;
    value: any;
  };
};

declare global {
  interface Window {
    tinymce?: TinyMCE;
  }
}

export {};

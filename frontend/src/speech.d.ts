interface SpeechRecognitionResultLike {
  transcript: string;
}
interface SpeechRecognitionAlternativeList {
  [index: number]: SpeechRecognitionResultLike;
  length: number;
}
interface SpeechRecognitionResultList {
  [index: number]: SpeechRecognitionAlternativeList;
  length: number;
}
interface SpeechRecognitionEvent extends Event {
  results: SpeechRecognitionResultList;
}
interface SpeechRecognition extends EventTarget {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  continuous: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((event: SpeechRecognitionEvent) => void) | null;
  onerror: ((event: Event) => void) | null;
  onend: (() => void) | null;
}

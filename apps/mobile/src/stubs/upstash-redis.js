// Mobil derlemede @upstash/redis yer tutucusu (14 Ara 2026). Uygulama @lib/forecast'tan yalnız MODELS'i kullanır; o dosya
// sunucudaki kullanım sayacı için lib/usage.js → @upstash/redis'i içe aldığından, paket kökte kurulu değilken (Codemagic,
// temiz kurulum) Vite derlemesi duruyordu. Sayaç uygulamada hiç çalışmaz; bu sınıf yalnız içe aktarmayı karşılar.
export class Redis {
  constructor() {}
  static fromEnv() {
    return new Redis();
  }
}

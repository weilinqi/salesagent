import type { PreparationProfile } from './CustomerPreparation'

export const DEFAULT_MALE_VOICE = 'male-qn-qingse'
export const DEFAULT_FEMALE_VOICE = 'female-chengshu'

// Only explicit customer identity fields determine the default. A student's
// name, the salesperson's notes, and a generic "家长" do not establish gender.
const female = /妈妈|母亲|奶奶|姥姥|外婆|祖母|女士|女性|女家长|女学生|女儿本人|姨妈|姑姑|婶婶|阿姨/
const male = /爸爸|父亲|爷爷|姥爷|外公|祖父|先生|男性|男家长|男学生|儿子本人|叔叔|伯伯|舅舅/

export function defaultVoiceForProfile(profile: Partial<PreparationProfile>): string {
  for (const field of [profile.customer_name, profile.target]) {
    const text = field?.trim() || ''
    const isFemale = female.test(text)
    const isMale = male.test(text)
    if (isFemale !== isMale) return isFemale ? DEFAULT_FEMALE_VOICE : DEFAULT_MALE_VOICE
  }
  return DEFAULT_MALE_VOICE
}

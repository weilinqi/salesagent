/**
 * SPIN Store - Zustand state management for SPIN preparation
 */
import { create } from 'zustand'
import axios from 'axios'
import { spinApi, CustomerContext, SpinQuestionList, InvestigationResult } from '../api/spin'
import type { Background } from '../components/business/practice/CustomerPreparation'

interface SpinState {
  // 步骤
  currentStep: 'info' | 'investigation' | 'pain_points' | 'questions'
  setCurrentStep: (step: 'info' | 'investigation' | 'pain_points' | 'questions') => void

  // 客户基本信息
  customerName: string
  setCustomerName: (name: string) => void
  customerContext: CustomerContext | null
  setCustomerContext: (context: CustomerContext) => void

  // 调查状态
  isInvestigating: boolean
  investigationResult: InvestigationResult | null
  /** 统一的公开资料（带来源），来自 /practice/preparation/background */
  background: Background | null
  investigateError: string | null
  investigate: (customerName: string) => Promise<void>

  // 痛点确认
  confirmedPains: string[]
  togglePain: (pain: string) => void
  addCustomPain: (pain: string) => void
  removePain: (pain: string) => void

  // 问题清单
  questionList: SpinQuestionList | null
  isGenerating: boolean
  generateError: string | null
  generateQuestions: () => Promise<void>

  // 清理
  reset: () => void
}

export const useSpinStore = create<SpinState>((set, get) => ({
  currentStep: 'info',
  setCurrentStep: (step) => set({ currentStep: step }),

  customerName: '',
  setCustomerName: (name) => set({ customerName: name }),

  customerContext: null,
  setCustomerContext: (context) => set({ customerContext: context }),

  isInvestigating: false,
  investigationResult: null,
  background: null,
  investigateError: null,
  investigate: async (customerName) => {
    if (!customerName.trim()) {
      set({ investigateError: '请输入客户名称' })
      return
    }

    set({ isInvestigating: true, investigateError: null, investigationResult: null, background: null })

    try {
      // Step 1: 先调用后端 MCP 搜索接口获取网络上下文
      let searchContext = ''
      try {
        const searchResp = await fetch('/api/v1/spin/web-search', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ query: customerName })
        })
        const searchData = await searchResp.json()
        if (searchData.success && searchData.context) {
          searchContext = searchData.context
        }
      } catch {
        // 搜索失败则跳过，继续用LLM知识
      }

      // Step 2: 调用后端调查API（带上搜索上下文）
      const response = await fetch('/api/v1/spin/investigate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ customer_name: customerName, search_context: searchContext })
      })

      const result = await response.json()

      if (result.success && result.data) {
        set({
          investigationResult: result.data,
          isInvestigating: false,
          currentStep: 'investigation'
        })

        // 统一调研：额外拉一份带来源的公开资料（失败不影响主流程）
        const organization = (result.data as { company?: string }).company || customerName
        const target = (result.data as { title?: string; name?: string }).title
          || (result.data as { name?: string }).name || ''
        const needs = ((result.data as { potential_pains?: string[] }).potential_pains || []).join('、')
        void axios.post('/api/v1/practice/preparation/background', {
          target,
          organization,
          product: '',
          needs,
          training_mode: 'full',
        }).then((resp) => {
          set({ background: resp.data as Background })
        }).catch(() => {
          // 公开资料不可用时保持为空，页面自动回退到原有展示
        })
      } else {
        set({
          investigateError: result.error || '调查失败',
          isInvestigating: false
        })
      }
    } catch (error) {
      set({
        investigateError: error instanceof Error ? error.message : '调查失败',
        isInvestigating: false
      })
    }
  },

  confirmedPains: [],
  togglePain: (pain) => {
    const { confirmedPains } = get()
    if (confirmedPains.includes(pain)) {
      set({ confirmedPains: confirmedPains.filter(p => p !== pain) })
    } else {
      set({ confirmedPains: [...confirmedPains, pain] })
    }
  },
  addCustomPain: (pain) => {
    const { confirmedPains } = get()
    if (!confirmedPains.includes(pain)) {
      set({ confirmedPains: [...confirmedPains, pain] })
    }
  },
  removePain: (pain) => {
    set({ confirmedPains: get().confirmedPains.filter(p => p !== pain) })
  },

  questionList: null,
  isGenerating: false,
  generateError: null,
  generateQuestions: async () => {
    const { customerContext } = get()
    if (!customerContext) {
      set({ generateError: '请先填写客户背景' })
      return
    }

    set({ isGenerating: true, generateError: null })

    try {
      const questionList = await spinApi.generateQuestions(customerContext)
      set({
        questionList,
        isGenerating: false,
        currentStep: 'questions'
      })
    } catch (error) {
      set({
        generateError: error instanceof Error ? error.message : '生成失败',
        isGenerating: false
      })
    }
  },

  reset: () => set({
    currentStep: 'info',
    customerName: '',
    customerContext: null,
    isInvestigating: false,
    investigationResult: null,
    background: null,
    investigateError: null,
    confirmedPains: [],
    questionList: null,
    isGenerating: false,
    generateError: null
  })
}))

export default useSpinStore

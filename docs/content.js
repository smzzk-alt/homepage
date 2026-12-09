'use strict';

window.ACADEMY = {
  name: '하나수학앤독서학원',
  phone: '010-3594-7222',
  phoneHref: 'tel:01035947222',
  address: '서울특별시 양천구 오목로 19, 3층 301호',
  registration: '6257',
  blog: 'https://blog.naver.com/nowclasssw',
  map: 'https://m.place.naver.com/place/18840125/location',

  // Set only after approving and testing the external form, intake, and privacy notice.
  // The form receives non-personal search params "course" and "grade"; it must map those values.
  consultationUrl: '',

  grades: {
    all: '전체',
    preschool: '유치부',
    lower: '초등 저학년',
    middle: '초등 중학년',
    upper: '초등 고학년',
  },
  programs: [
    {
      id: 'thinking',
      name: '사고력 수학',
      en: 'THINK & DISCOVER',
      grades: ['preschool', 'lower'],
      image: 'course-thinking.svg',
      desc: '교구를 만지고, 규칙을 찾고, 내가 생각한 방법을 설명합니다.',
      goal: '도형과 수의 규칙을 발견하고, 하나의 문제를 여러 방법으로 생각해 봅니다.',
      method: '교구·퍼즐 활동으로 직접 관찰하고, 찾은 규칙을 말이나 그림으로 설명합니다.',
      example: '색과 모양이 반복되는 칩 배열에서 다음 칩을 예상하고, 그 이유를 설명해 봅니다.',
    },
    {
      id: 'math',
      name: '교과 수학',
      en: 'UNDERSTAND & SOLVE',
      grades: ['lower', 'middle', 'upper'],
      image: 'course-math.svg',
      desc: '지금 이해한 곳에서 시작해 개념을 다지고, 스스로 풀이를 설명합니다.',
      goal: '교과 개념을 정확히 이해하고, 배운 것을 새 문제에 적용합니다.',
      method: '이해도를 살펴 필요한 기초부터 보충하고, 그림과 식을 연결해 풀이를 확인합니다.',
      example: '문장제를 읽고 주어진 조건에 표시한 뒤, 그림과 식으로 나타내고 풀이 이유를 말해 봅니다.',
    },
    {
      id: 'reading',
      name: '독서 · 문해력',
      en: 'READ & EXPRESS',
      grades: ['lower', 'middle'],
      image: 'course-reading.svg',
      desc: '책에서 만난 어휘를 이해하고 자기 말과 글로 활용합니다.',
      goal: '읽은 내용을 정리하고, 책 속 근거를 들어 자기 생각을 표현합니다.',
      method: '읽기 전 낯선 어휘를 살피고, 읽은 뒤 대화·발표·짧은 글로 정리합니다.',
      example: '지식책의 한 문단을 읽고 알게 된 사실을 한 문장으로 말한 뒤, 근거가 된 문장을 찾아봅니다.',
    },
  ],

  // Add only approved public notices. Open/close dates are inclusive in Korea
  // (YYYY-MM-DD); archive: true prevents a historical news item appearing as active.
  // Optional active program fields: programId, grades (grade IDs), schedule (public text).
  recruitment: [
    {
      title: '11월 하나수학앤독서학원 소식',
      url: 'https://blog.naver.com/nowclasssw/224463545474',
      publishedOn: '2026-11-03',
      archive: true,
    },
  ],
  posts: [
    {
      tag: '교육 철학', date: '2026.10.29', title: '선생님이 바로 답을 알려주지 않는 이유',
      desc: '작은 질문과 힌트가 아이의 다음 생각을 여는 순간.', id: '224457366522',
    },
    {
      tag: '독서 이야기', date: '2026.10.23', title: '어휘 공부를 해도 글을 잘 못 읽어요',
      desc: '배운 단어를 읽고, 말하고, 써보는 세 단계.', id: '224450858010',
    },
    {
      tag: '수학 이야기', date: '2026.08.13', title: '개별 진도 수학의 장점',
      desc: '각자의 위치에서 자기 속도로 성장하는 수업.', id: '224377220558',
    },
  ],
};

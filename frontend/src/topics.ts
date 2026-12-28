/** Names for the topics listed under "Topics" in docs/design.md. */
const names: Record<string, string> = {
  skills: 'Skills',
  projects: 'Projects',
  experience: 'Experience',
  cs_fundamentals: 'CS fundamentals',
  behavioral: 'Behavioural',
  architecture: 'Architecture',
  database: 'Database',
  api_backend: 'API and backend',
  auth_security: 'Login and security',
  error_handling: 'Error handling',
  testing: 'Testing',
  frontend: 'Frontend',
}

export const topicName = (topic: string) => names[topic] ?? topic

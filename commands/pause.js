const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');

module.exports = {
	data: new SlashCommandBuilder()
		.setName('pause')
		.setDescription('Pauses/unpauses the music player.'),
	async execute(interaction) {

        const memberVoiceChannel = interaction.member.voice.channel;

        if (!queue.get(interaction.guildId)){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (queue.get(interaction.guildId).voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
        } else{
            const { player } = require('./play.js');
            if (queue.get(interaction.guildId).playing == true){
                queue.get(interaction.guildId).playing = false;
                player.pause();
                await interaction.reply({content:':white_check_mark: Player paused.', ephemeral:false});
            }else{
                queue.get(interaction.guildId).playing = true;
                player.unpause();
                await interaction.reply({content:':white_check_mark: Player unpaused.', ephemeral:false});
            }
            
        
        }
		
	},
};